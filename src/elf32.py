"""Pure-Python 32-bit x86 ELF Relocatable Object (`ET_REL` / `EM_386`) Writer.

Serializes an `EncodedProgram` into a standard-compliant 32-bit ELF `.o` object file
with `.text`, `.data`, `.bss`, `.rodata`, `.symtab`, `.strtab`, `.shstrtab`, and
`.rel.*` relocation tables — directly linkable with `ld -m elf_i386` and `gcc -m32`.

Uses ONLY Python 3 standard library — zero external packages, zero subprocess calls.
"""

from __future__ import annotations

import struct

from src.encoder import EncodedProgram, RelocationEntry, SymbolEntry

# ELF Header constants
EI_CLASS_32 = 1
EI_DATA_LSB = 1
EV_CURRENT = 1
ET_REL = 1
EM_386 = 3
ELF32_EHSIZE = 52
ELF32_SHENTSIZE = 40

# Section header types
SHT_NULL = 0
SHT_PROGBITS = 1
SHT_SYMTAB = 2
SHT_STRTAB = 3
SHT_NOBITS = 8
SHT_REL = 9

# Section header flags
SHF_WRITE = 0x1
SHF_ALLOC = 0x2
SHF_EXECINSTR = 0x4
SHF_INFO_LINK = 0x40

# Special section indices
SHN_UNDEF = 0
SHN_ABS = 0xFFF1

# Symbol binding, type, visibility
STB_LOCAL = 0
STB_GLOBAL = 1
STB_WEAK = 2

STT_NOTYPE = 0
STT_OBJECT = 1
STT_FUNC = 2
STT_SECTION = 3

STV_DEFAULT = 0
STV_HIDDEN = 2


class _StringTable:
    """ELF NUL-terminated string table builder."""

    def __init__(self) -> None:
        self._buf = bytearray(b"\x00")
        self._offsets: dict[str, int] = {"": 0}

    def add(self, s: str) -> int:
        if not s:
            return 0
        existing = self._offsets.get(s)
        if existing is not None:
            return existing
        off = len(self._buf)
        raw = s.encode("utf-8")
        self._buf.extend(raw)
        self._buf.append(0)
        self._offsets[s] = off
        return off

    def to_bytes(self) -> bytes:
        return bytes(self._buf)


def _align_up(offset: int, align: int) -> int:
    if align <= 1:
        return offset
    rem = offset % align
    return offset if rem == 0 else (offset + align - rem)


def _stt_code(sym_type: str) -> int:
    if sym_type == "FUNC":
        return STT_FUNC
    if sym_type == "OBJECT":
        return STT_OBJECT
    return STT_NOTYPE


def _stb_code(binding: str) -> int:
    if binding == "GLOBAL":
        return STB_GLOBAL
    if binding == "WEAK":
        return STB_WEAK
    return STB_LOCAL


def _stv_code(vis: str) -> int:
    if vis == "HIDDEN":
        return STV_HIDDEN
    return STV_DEFAULT


def to_elf32_object(encoded: EncodedProgram) -> bytes:
    """Serialize `encoded` into a valid 32-bit i386 `ET_REL` ELF `.o` binary."""
    sec_bytes = encoded.all_section_bytes()
    text_data = sec_bytes.get(".text", b"")
    data_data = sec_bytes.get(".data", b"")
    rodata_data = sec_bytes.get(".rodata", b"")
    bss_size = encoded.bss_size

    # Group relocations by target section
    relocs_by_sec: dict[str, list[RelocationEntry]] = {}
    for rel in encoded.relocations:
        relocs_by_sec.setdefault(rel.section, []).append(rel)

    has_rodata = (
        len(rodata_data) > 0
        or ".rodata" in relocs_by_sec
        or any(s.section == ".rodata" for s in encoded.symbols)
        or any(r.is_section_sym and r.symbol == ".rodata" for r in encoded.relocations)
    )

    # Extra custom PROGBITS sections if any were created
    extra_secs = [
        k for k in sec_bytes if k not in (".text", ".data", ".rodata", ".bss") and len(sec_bytes[k]) > 0
    ]

    # Plan section indices in standard GNU `as` order:
    # 0: NULL
    # 1: .text (+ optional .rel.text)
    # .. .data (+ optional .rel.data)
    # .. .bss
    # .. [.rodata (+ optional .rel.rodata)]
    # .. .note.GNU-stack
    # .. .symtab, .strtab, .shstrtab
    sec_plan: list[dict[str, object]] = [
        {
            "name": "",
            "type": SHT_NULL,
            "flags": 0,
            "data": b"",
            "size": 0,
            "link": 0,
            "info": 0,
            "align": 0,
            "entsize": 0,
        }
    ]
    sec_index_by_name: dict[str, int] = {}

    def add_alloc_section(name: str, sh_type: int, sh_flags: int, payload: bytes, nobits_size: int = 0) -> None:
        idx = len(sec_plan)
        sec_index_by_name[name] = idx
        align = max(1, encoded.section_aligns.get(name, 1))
        sec_plan.append(
            {
                "name": name,
                "type": sh_type,
                "flags": sh_flags,
                "data": b"" if sh_type == SHT_NOBITS else payload,
                "size": nobits_size if sh_type == SHT_NOBITS else len(payload),
                "link": 0,
                "info": 0,
                "align": align,
                "entsize": 0,
            }
        )
        if name in relocs_by_sec and relocs_by_sec[name]:
            sec_plan.append(
                {
                    "name": f".rel{name}",
                    "type": SHT_REL,
                    "flags": SHF_INFO_LINK,
                    "data": b"",  # filled once .symtab is built
                    "size": 0,
                    "link": 0,  # patched to symtab_idx
                    "info": idx,
                    "align": 4,
                    "entsize": 8,
                    "target_sec": name,
                }
            )

    add_alloc_section(".text", SHT_PROGBITS, SHF_ALLOC | SHF_EXECINSTR, text_data)
    add_alloc_section(".data", SHT_PROGBITS, SHF_ALLOC | SHF_WRITE, data_data)
    add_alloc_section(".bss", SHT_NOBITS, SHF_ALLOC | SHF_WRITE, b"", nobits_size=bss_size)
    if has_rodata:
        add_alloc_section(".rodata", SHT_PROGBITS, SHF_ALLOC, rodata_data)
    for esec in extra_secs:
        add_alloc_section(esec, SHT_PROGBITS, SHF_ALLOC, sec_bytes[esec])

    # Non-executable stack marker section so modern `ld` / `gcc -m32` links with zero warnings
    sec_plan.append(
        {
            "name": ".note.GNU-stack",
            "type": SHT_PROGBITS,
            "flags": 0,
            "data": b"",
            "size": 0,
            "link": 0,
            "info": 0,
            "align": 1,
            "entsize": 0,
        }
    )

    # Build `.strtab` and `.symtab` (ELF requires ALL STB_LOCAL symbols before any GLOBAL/WEAK!)
    strtab = _StringTable()
    sym_blobs: list[bytes] = [struct.pack("<IIIBBH", 0, 0, 0, 0, 0, SHN_UNDEF)]

    section_sym_idx: dict[str, int] = {}
    for sname, sh_idx in sec_index_by_name.items():
        section_sym_idx[sname] = len(sym_blobs)
        st_info = (STB_LOCAL << 4) | STT_SECTION
        sym_blobs.append(struct.pack("<IIIBBH", 0, 0, 0, st_info, STV_DEFAULT, sh_idx))

    # Deduplicate and partition user symbols into locals vs globals/weaks/undefined
    seen_user_syms: dict[str, SymbolEntry] = {}
    for sym in encoded.symbols:
        seen_user_syms[sym.name] = sym
    for rel in encoded.relocations:
        if not rel.is_section_sym and rel.symbol not in seen_user_syms:
            seen_user_syms[rel.symbol] = SymbolEntry(
                name=rel.symbol,
                section=None,
                value=0,
                binding="GLOBAL",
            )

    local_syms: list[SymbolEntry] = []
    global_syms: list[SymbolEntry] = []
    for sym in seen_user_syms.values():
        if sym.section is None or sym.binding in ("GLOBAL", "WEAK"):
            global_syms.append(sym)
        else:
            local_syms.append(sym)

    named_sym_idx: dict[str, int] = {}

    def append_user_sym(sym: SymbolEntry, force_local: bool) -> None:
        if sym.section is None:
            shndx = SHN_UNDEF
            bind_code = STB_WEAK if sym.binding == "WEAK" else STB_GLOBAL
        elif sym.section == "*ABS*":
            shndx = SHN_ABS
            bind_code = STB_LOCAL if force_local else _stb_code(sym.binding)
        else:
            shndx = sec_index_by_name[sym.section]
            bind_code = STB_LOCAL if force_local else _stb_code(sym.binding)

        name_off = strtab.add(sym.name)
        st_info = (bind_code << 4) | _stt_code(sym.sym_type)
        st_other = _stv_code(sym.visibility)
        named_sym_idx[sym.name] = len(sym_blobs)
        sym_blobs.append(
            struct.pack(
                "<IIIBBH",
                name_off,
                sym.value & 0xFFFFFFFF,
                sym.size & 0xFFFFFFFF,
                st_info,
                st_other,
                shndx,
            )
        )

    for sym in local_syms:
        append_user_sym(sym, force_local=True)

    first_non_local_idx = len(sym_blobs)

    for sym in global_syms:
        append_user_sym(sym, force_local=False)

    symtab_bytes = b"".join(sym_blobs)
    strtab_bytes = strtab.to_bytes()

    symtab_idx = len(sec_plan)
    strtab_idx = symtab_idx + 1
    shstrtab_idx = symtab_idx + 2

    sec_plan.append(
        {
            "name": ".symtab",
            "type": SHT_SYMTAB,
            "flags": 0,
            "data": symtab_bytes,
            "size": len(symtab_bytes),
            "link": strtab_idx,
            "info": first_non_local_idx,
            "align": 4,
            "entsize": 16,
        }
    )
    sec_plan.append(
        {
            "name": ".strtab",
            "type": SHT_STRTAB,
            "flags": 0,
            "data": strtab_bytes,
            "size": len(strtab_bytes),
            "link": 0,
            "info": 0,
            "align": 1,
            "entsize": 0,
        }
    )

    # Encode `.rel.*` payloads now that symbol indices and `symtab_idx` are finalized
    for entry in sec_plan:
        if entry["type"] == SHT_REL:
            tsec = str(entry["target_sec"])
            rel_chunks: list[bytes] = []
            for rel in relocs_by_sec[tsec]:
                if rel.is_section_sym:
                    sidx = section_sym_idx[rel.symbol]
                else:
                    sidx = named_sym_idx[rel.symbol]
                r_info = (sidx << 8) | (rel.r_type & 0xFF)
                rel_chunks.append(struct.pack("<II", rel.offset & 0xFFFFFFFF, r_info))
            rblob = b"".join(rel_chunks)
            entry["data"] = rblob
            entry["size"] = len(rblob)
            entry["link"] = symtab_idx

    # Build `.shstrtab`
    shstrtab = _StringTable()
    for entry in sec_plan:
        entry["name_off"] = shstrtab.add(str(entry["name"]))
    shstr_name_off = shstrtab.add(".shstrtab")
    shstrtab_bytes = shstrtab.to_bytes()

    sec_plan.append(
        {
            "name": ".shstrtab",
            "name_off": shstr_name_off,
            "type": SHT_STRTAB,
            "flags": 0,
            "data": shstrtab_bytes,
            "size": len(shstrtab_bytes),
            "link": 0,
            "info": 0,
            "align": 1,
            "entsize": 0,
        }
    )

    # Layout section payloads sequentially after the 52-byte ELF32 header
    out = bytearray(ELF32_EHSIZE)
    for entry in sec_plan:
        sh_type = int(entry["type"])
        if sh_type == SHT_NULL:
            entry["offset"] = 0
            continue
        align = int(entry["align"])
        aligned_pos = _align_up(len(out), align)
        if aligned_pos > len(out):
            out.extend(b"\x00" * (aligned_pos - len(out)))
        entry["offset"] = len(out)
        if sh_type != SHT_NOBITS:
            payload = bytes(entry["data"])  # type: ignore[arg-type]
            out.extend(payload)

    # Align section header table to 4-byte boundary
    e_shoff = _align_up(len(out), 4)
    if e_shoff > len(out):
        out.extend(b"\x00" * (e_shoff - len(out)))

    # Append section headers (`Elf32_Shdr` = 40 bytes each)
    for entry in sec_plan:
        out.extend(
            struct.pack(
                "<IIIIIIIIII",
                int(entry["name_off"]),
                int(entry["type"]),
                int(entry["flags"]),
                0,  # sh_addr = 0 in ET_REL
                int(entry["offset"]),
                int(entry["size"]),
                int(entry["link"]),
                int(entry["info"]),
                int(entry["align"]),
                int(entry["entsize"]),
            )
        )

    # Write 52-byte `Elf32_Ehdr` at offset 0
    e_ident = b"\x7fELF" + bytes([EI_CLASS_32, EI_DATA_LSB, EV_CURRENT, 0]) + (b"\x00" * 8)
    ehdr = e_ident + struct.pack(
        "<HHIIIIIHHHHHH",
        ET_REL,
        EM_386,
        EV_CURRENT,
        0,  # e_entry
        0,  # e_phoff
        e_shoff,
        0,  # e_flags
        ELF32_EHSIZE,
        0,  # e_phentsize
        0,  # e_phnum
        ELF32_SHENTSIZE,
        len(sec_plan),
        shstrtab_idx,
    )
    out[:ELF32_EHSIZE] = ehdr
    return bytes(out)
