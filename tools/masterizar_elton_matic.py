#!/usr/bin/env python3
"""Fase 3 masterização: aplica preset da biblioteca online (reborn-338-samples
mastering/presets/*.json) como chunk MBUS v2 nas músicas do Elton Matic.

Só o chunk MBUS entra (os presets da biblioteca só definem master_bus, sem
strips MSTR/VSTR): patterns/mix/efeitos ficam byte a byte intactos — o diff
é o tamanho do CAT + o chunk acrescentado no fim, como o writer do Reborn
(crates/rbs: fork chunks por último; o ReBirth original ignora chunk
desconhecido e abre com defaults, D-MST-4).

Mapeamento (sem chutar estilo; BPM não atribui estilo):
- série Black Tie (mods Black Tie = hard techno no catálogo rbm-styles):
  hard-techno-schranz; "Black Tie - Detroit" = detroit techno no catálogo
  de estilos (rbs-styles.json): detroit-techno.
- catálogo de estilos: Bumbo drum & bass, Cancan/JEOVÁ/Piano Bar hard
  techno, São Paulo minimal techno -> drum-and-bass / hard-techno-schranz /
  minimal-deep.
- Night Chase: hard techno 132 BPM (ordem do Elton) -> hard-techno-schranz.
- Terracotta 4-Binha: mod "DnB - Black Tie Ragga Jungle Voltage" -> jungle.
- resto sem sinal claro ("sem estilo" no catálogo): techno genérico
  declarado.

Uso: masterizar_elton_matic.py <dir-presets> [--dry-run]
Escreve tools/masterizacao-elton-matic.json (manifesto com hashes).
"""
import hashlib, json, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SONGS = ROOT / "songs" / "Elton Matic"
PRESET_BYTE = {"None":0,"HardTechno":1,"Techno":2,"DrumAndBass":3,"House":4,
 "Acid":5,"Hardstyle":6,"Trance":7,"Psytrance":8,"Electro":9,"Dubstep":10,
 "MinimalDeep":11,"MelodicTechno":12,"LiquidDnb":13,"Neurofunk":14}
EXPLICIT = {
 "Bumbo.rbs": ("drum-and-bass", "catálogo: drum & bass (mod Red Stripe - Drum & Bass)"),
 "Cancan.rbs": ("hard-techno-schranz", "catálogo: hard techno"),
 "JEOVÁ.rbs": ("hard-techno-schranz", "catálogo: hard techno"),
 "Piano Bar.rbs": ("hard-techno-schranz", "catálogo: hard techno"),
 "São Paulo.rbs": ("minimal-deep", "catálogo: minimal techno"),
 "Night Chase - Cyberpunk DarkSynth.rbs": ("hard-techno-schranz", "ordem Elton: hard techno 132 BPM"),
 "Terracotta 4-Binha.rbs": ("jungle", "mod DnB - Black Tie Ragga Jungle Voltage"),
 "Black Tie - Detroit.rbs": ("detroit-techno", "catálogo: detroit techno"),
}
FLOATS = ["eq_hpf_hz","eq_peak_freq_hz","eq_peak_gain_db","eq_peak2_freq_hz",
 "eq_peak2_gain_db","eq_shelf_freq_hz","eq_shelf_gain_db","glue_threshold_db",
 "glue_ratio","glue_attack_ms","glue_release_ms","glue_makeup_db",
 "mb_xover_low_hz","mb_xover_high_hz"]
FLOATS_TAIL = ["mb_attack_ms","mb_release_ms","sat_drive_db","sat_mix",
 "clip_drive_db","clip_knee_db","img_mono_hz","img_width",
 "lim_ceiling_club_db","lim_ceiling_stream_db","lim_release_ms","lim_input_db"]

def mbus_body(preset):
    mb = preset["master_bus"]; name = preset["name"].encode()
    assert len(name) <= 64
    out = struct.pack("<H", 2)  # v2: nome do preset no fim
    out += bytes([mb["enabled"], PRESET_BYTE[mb["preset"]], mb["eq_bypass"],
        mb["glue_bypass"], mb["mb_bypass"], mb["sat_bypass"], mb["clip_bypass"],
        mb["img_bypass"], 0 if mb["lim_target"] == "Club" else 1,
        mb["lim_true_peak"], mb["lim_bypass"]])
    vals = [mb[k] for k in FLOATS] + list(mb["mb_threshold_db"]) + \
           list(mb["mb_ratio"]) + list(mb["mb_gain_db"]) + \
           [mb[k] for k in FLOATS_TAIL]
    assert len(vals) == 35
    out += struct.pack("<35f", *vals)
    assert len(out) == 153
    return out + bytes([len(name)]) + name

def chunk(tag, body):
    return tag + struct.pack(">I", len(body)) + body + (b"\0" if len(body) & 1 else b"")

def parse(data):
    assert data[:4] == b"CAT " and data[8:12] in (b"RB40", b"RBSE")
    size = struct.unpack(">I", data[4:8])[0]; end = 8 + size
    assert end == len(data), "trailing bytes"
    pos, tags, bpm, mod = 12, [], None, None
    while pos < end:
        tag, sz = data[pos:pos+4], struct.unpack(">I", data[pos+4:pos+8])[0]
        body = data[pos+8:pos+8+sz]; tags.append(tag)
        if tag == b"GLOB":
            bpm = struct.unpack(">I", body[2:6])[0] / 1000
            mod = body[15:80].split(b"\0")[0].decode("latin1")
        pos += 8 + sz + (sz & 1)
    assert pos == end
    return tags, bpm, mod

def choose(name):
    if name in EXPLICIT: return EXPLICIT[name]
    if name.startswith("Black Tie - "):
        return "hard-techno-schranz", "série Black Tie (hard techno no catálogo de mods)"
    return "techno", "sem estilo no catálogo: techno genérico declarado"

def main():
    presets_dir = Path(sys.argv[1]); dry = "--dry-run" in sys.argv
    presets = {p.stem: json.loads(p.read_text()) for p in presets_dir.glob("*.json")}
    manifest = []
    for f in sorted(SONGS.glob("*.rbs")):
        data = f.read_bytes(); tags, bpm, mod = parse(data)
        assert b"MBUS" not in tags and b"MSTR" not in tags and b"VSTR" not in tags, f.name
        pid, why = choose(f.name); preset = presets[pid]
        add = chunk(b"MBUS", mbus_body(preset))
        new = data[:4] + struct.pack(">I", len(data) - 8 + len(add)) + data[8:] + add
        # diff só o chunk: tudo antes do MBUS idêntico salvo o tamanho do CAT
        assert new[8:len(data)] == data[8:] and new[len(data):] == add
        tags2, bpm2, mod2 = parse(new)
        assert tags2 == tags + [b"MBUS"] and (bpm2, mod2) == (bpm, mod)
        if not dry: f.write_bytes(new)
        manifest.append({"file": f.name, "preset": pid, "preset_name": preset["name"],
            "why": why, "bpm": bpm, "mod": mod,
            "ceiling_db": preset["master_bus"]["lim_ceiling_club_db"]
                if preset["master_bus"]["lim_target"] == "Club"
                else preset["master_bus"]["lim_ceiling_stream_db"],
            "sha256_before": hashlib.sha256(data).hexdigest(),
            "sha256_after": hashlib.sha256(new).hexdigest(),
            "size_before": len(data), "size_after": len(new)})
        print(f"{f.name}\t{pid}\t{bpm}\t{mod}")
    if not dry:
        (ROOT / "tools" / "masterizacao-elton-matic.json").write_text(
            json.dumps({"date": "2026-12-15", "songs": manifest},
                       ensure_ascii=False, indent=1) + "\n")
    print(len(manifest), "músicas")

if __name__ == "__main__":
    main()
