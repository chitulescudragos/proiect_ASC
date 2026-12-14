# Arhitectura Sistemelor de Calcul (ASC) — Proiect `0x00`: Cod Mașină x86 Standard & Format Compact `X86C`

Implementare completă, **100% fără biblioteci externe și fără biblioteci de generare/interpretare Assembly** (exclusiv Python 3 Standard Library), a unui:
1. **Asamblor / Coder Standard x86 pe 32 de biți (sintaxa AT&T)** — generează cod mașină x86-32 identic **octet cu octet (100% byte-for-byte)** cu GNU Assembler (`as --32`), listări hexazecimale în stil `objdump -dr` și fișiere obiect **ELF32 relocabile (`.o`)** direct link-abile și executabile pe Linux cu `ld -m elf_i386` și `gcc -m32`.
2. **Coder & Decoder fără pierderi pentru noul format de cod mașină compact `X86C`** — arhitectură pe două niveluri (**Bytecode `X86C` MicroISA cu fuziune de macro-instrucțiuni** + **Container Entropic Adaptiv Multi-Mod cu antet de 1 octet**), optimizată competitiv pentru eficiență maximă de stocare și reconstrucție deterministă 100% fără pierderi.

---

## Echipa

> *Notă: Completați rândurile suplimentare cu datele colegilor de echipă (2–4 studenți, conform cerințelor proiectului).*

| Nr. | Nume | Prenume | Grupă / Serie |
| :-: | :--- | :--- | :--- |
| 1 | Chitulescu | Dragos-Mihai | 151 |
| 2 | *[Nume Student 2]* | *[Prenume Student 2]* | *[Grupă, ex: 151]* |
| 3 | *[Nume Student 3 — opțional]* | *[Prenume Student 3 — opțional]* | *[Grupă]* |
| 4 | *[Nume Student 4 — opțional]* | *[Prenume Student 4 — opțional]* | *[Grupă]* |

---

## Rezumatul Rezultatelor Verificate

| Criteriu de Evaluare | Setul Oficial (`90` programe) | Setul Sintetic Hidden (`16` programe) | Total (`106` programe) |
| :--- | :---: | :---: | :---: |
| **Echivalență byte-for-byte cu GNU `as --32`** (`.text`, `.data`, `.rodata`, `.bss`, relocări ELF32) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| **Decodare `X86C` fără pierderi (Lossless Round-Trip)** (`IR` + `Cod Mașină` + `ASM -> Cod Mașină`) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| Dimensiune sursă AT&T Assembly (`.asm`) | `54,018 B` | `13,854 B` | `67,872 B` |
| Dimensiune obiecte relocabile ELF32 (`.o`) | `82,808 B` | `15,612 B` | `98,420 B` |
| Dimensiune cod mașină standard `.text` | `7,270 B` | `1,907 B` | `9,177 B` |
| Dimensiune payload standard (`.text + .data + .rodata`) | `9,429 B` | `2,661 B` | `12,090 B` |
| Dimensiune Layer-1 `X86C` MicroISA brut (necomprimat) | `8,833 B` | `2,924 B` | `11,757 B` |
| **Dimensiune finală cod mașină compact `.x86c`** | **`6,930 B`** | **`2,569 B`** | **`9,499 B`** |
| **Raport de compresie `Standard Payload / .x86c`** | **`1.361x` (`-26.50%`)** | **`1.036x`** | **`1.273x` (`-21.43%`)** |
| **Raport de compresie `Sursă .asm / .x86c`** | **`7.795x` (`-87.17%`)** | **`5.393x`** | **`7.145x` (`-86.00%`)** |
| **Raport de compresie `Obiect ELF32 .o / .x86c`** | **`11.949x` (`-91.63%`)** | **`6.077x`** | **`10.361x` (`-90.35%`)** |
| Cost mediu pe instrucțiune (`.x86c` program complet vs `.text` standard) | **`24.00 biți/instr`** vs `25.18 biți/instr` | `39.00 biți/instr` | `26.79 biți/instr` |

> **Observație cheie:** Pe setul oficial de 90 de programe (`2,310` instrucțiuni), întreaga colecție de fișiere `.x86c` ocupă doar **`6,930` octeți** — fiind **mai mică chiar și decât secțiunea `.text` brută singură (`7,270` octeți)**, deși fiecare fișier `.x86c` este **100% auto-conținut** și păstrează fără nicio pierdere toate secțiunile (`.text`, `.data`, `.rodata`, `.bss`), toate șirurile de caractere UTF-8, constantele `.equ`/`=`, vizibilitatea simbolurilor (`.globl`, `.hidden`), etichetele și informațiile de relocare!

---

## Arhitectura Sistemului

Proiectul este proiectat modular în pachetul `src/`, folosind o reprezentare intermediară comună (`Program` IR) care decuplează analiza sintactică AT&T de codificarea standard x86-32 și de codec-ul compact `X86C`:

```text
                       ┌──────────────────────────────┐
   Fișier .asm (AT&T) ─▶  Frontend Parser & AST / IR  │ (src/parser.py, src/ir.py)
                       └──────────────┬───────────────┘
                                      │ Program IR
                 ┌────────────────────┴────────────────────┐
                 ▼                                         ▼
  ┌──────────────────────────────┐          ┌──────────────────────────────┐
  │ Standard x86-32 Encoder      │          │ Layer 1: X86C MicroISA Coder │
  │ (ModR/M, SIB, Relaxare Jcc)  │          │ (Macro-Op Fusion, Varints)   │
  │ src/x86_tables.py, encoder.py│          │ src/compact_isa.py           │
  └──────────────┬───────────────┘          └──────────────┬───────────────┘
                 │                                         ▼
     ┌───────────┼───────────┐              ┌──────────────────────────────┐
     ▼           ▼           ▼              │ Layer 2: Container Entropic  │
  .bin        .hex         .o (ELF32)       │ Adaptiv Multi-Mod (1B hdr)   │
 (cod brut) (disasm)    (src/elf32.py)      │ src/compact_codec.py         │
                             │              └──────────────┬───────────────┘
                             ▼                             ▼
                   Executabil Linux 32-bit          Fișier .x86c ──▶ Decoder ──▶ .asm / Program IR
                   (ld -m elf_i386 / gcc -m32)                      (100% Lossless)
```

### 1. Analizorul Sintactic AT&T x86-32 & Reprezentarea Intermediară (`src/ir.py`, `src/parser.py`)
- **Suport complet pentru gramatica GNU `as` AT&T pe 32 de biți**:
  - **Expresii simbolice și aritmetice (`Expr`)**: literali întregi (zecimal, hexazecimal `0x...`, binar `0b...`, octal, literali caracter `$'A'`, `$'+'`, `$'\n'`, `$'\0'`), literali în virgulă mobilă, referințe la contorul curent de secțiune `.`, operatori unari (`+`, `-`, `~`, `!`) și binari (`+`, `-`, `*`, `/`, `%`, `<<`, `>>`, `&`, `|`, `^`) cu împărțire întreagă cu trunchiere spre zero identică cu GNU `as` (ex: `n = (. - v) / 4`, `(LIM + 1) * OCTETI`, `a+OCTETI-4`, `$(1 << 23)`).
  - **Operanzi x86-32 (`Operand`)**: registre generale pe 8/16/32 biți (`%al`..`%edi`), stiva FPU x87 (`%st`, `%st(0)`..`%st(7)`), registre vectoriale MMX/SSE/SSE2 (`%mm0`..`%mm7`, `%xmm0`..`%xmm7`), imediați `$expr`, adresare memorie completă `[%seg:]disp(%base, %index, scale)`, ținte directe de salt și ținte indirecte (`*%eax`, `*(%ebx)`, `*table(,%ecx,4)`).
  - **Directive și secțiuni**: `.text`, `.data`, `.bss`, `.section .rodata`, `.globl`/`.global` (inclusiv liste multi-simbol `.globl main, memcpy`), `.hidden`, `.equ` / `.set` / `simbol = expr`, `.byte`, `.word`/`.short`, `.long`/`.int`, `.quad`, `.float`/`.single`, `.double`, `.ascii`, `.asciz`/`.string` (cu păstrarea exactă a diacriticelor UTF-8 românești și decodarea secvențelor escape C), `.space`/`.skip`/`.zero`, `.balign`/`.align`/`.p2align`.
  - **Comentarii și separatori**: comentarii de linie `#` (protejate în interiorul șirurilor `"..."` și caracterelor `'#'`), comentarii bloc `/* ... */` și instrucțiuni multiple pe aceeași linie separate prin `;`.
  - **Serializator determinist (`format_asm`)**: reconstruiește cod Assembly AT&T canonic a cărui re-asamblare cu GNU `as --32` produce exact aceiași octeți pe toate cele **106/106** programe.

### 2. Codificatorul Standard x86-32 & Generatorul ELF32 (`src/x86_tables.py`, `src/encoder.py`, `src/elf32.py`)
- **Asamblare multi-pass cu relaxare iterativă a salturilor**: toate salturile locale intra-secțiune (`jmp`, toate condițiile și aliasurile `jcc`: `je/jz`, `jne/jnz`, `jb/jnae/jc`, `jae/jnb/jnc`, `jbe/jna`, `ja/jnbe`, `jl/jnge`, `jge/jnl`, `jle/jng`, `jg/jnle`, `jp/jpe`, `jnp/jpo`, `jo`, `jno`, `js`, `jns`) pornesc în forma scurtă `rel8` (2 octeți) și sunt extinse iterativ la `rel32` (5/6 octeți) până la atingerea punctului fix, gestionând corect lanțurile de relaxare în cascadă la pragul de `-128..+127` octeți.
- **Fidelitate 100% față de regulile de selecție opcode din GNU `as --32`**:
  - Optimizarea `moffs32` (`A0`..`A3`) pentru transferuri directe `%al`/`%ax`/`%eax <-> simbol_memorie` fără registru bază/index.
  - Prioritizarea formei `83 /r ib` (`imm8` extins cu semn) față de forma scurtă de acumulator (`05`/`2D`/`3D` etc.) atunci când constanta încape în `[-128, 127]` pe 16/32 biți, respectiv folosirea formei dedicate de acumulator pentru constante pe 32 de biți sau `%al` pe 8 biți.
  - Cazurile speciale ModR/M + SIB: `(%esp)` codificat cu octet SIB `0x24`, `(%ebp)` codificat cu `mod=01, disp8=0x00`, adresare index-only `(,%reg,scale)` cu `mod=00, rm=100, base=101, disp32`, prefix de dimensiune operand `0x66` pentru instrucțiuni pe 16 biți (`movw`, `addw`, `cbtw`, `pushw`, `xchgw` etc.) și prefixe de segment (`%cs`..`%gs`).
  - Acoperire completă ISA: transfer date (`mov*`, `movz*`, `movs*`, `leal`, `xchg*` cu forma de 1 octet `90+r` pentru `%eax`, `push*`/`pop*`, `pushal`/`popal`, `cmovcc`), ALU, înmulțire/împărțire (`mul`, `imul` cu 1, 2 și 3 operanzi, `div`, `idiv`, `cltd`, `cwtl`, `cbtw`), deplasări/rotații (`$1`, `$imm8`, `%cl`), operații pe biți (`bsfl`, `bsrl`, `popcntl`, `bt`/`bts`/`btr`/`btc`, `setcc`), șiruri (`rep`/`repe`/`repne` + `movs*`/`stos*`/`lods*`/`scas*`/`cmps*`), **x87 FPU** și **SSE/SSE2** (`movss`/`movsd`, aritmetică scalară/vectorială, conversii `cvt*`, comparații `ucomis*`, `movd`).
- **Scriitor ELF32 Relocabil (`src/elf32.py`)**: construiește direct în Python fișiere obiect ELF pe 32 de biți (`ET_REL`, `EM_386`) cu secțiunile `.text`, `.data`, `.rodata`, `.bss`, `.symtab`, `.strtab`, `.shstrtab`, `.rel.text`, `.rel.data`, `.rel.rodata`, simboluri `STB_LOCAL`/`STB_GLOBAL`, vizibilitate `STV_HIDDEN` și relocări `R_386_32` / `R_386_PC32` (cu addend implicit `-4` identic cu GNU `as --32`).

### 3. Noul Cod Mașină Compact `X86C` (`src/compact_isa.py`, `src/compact_codec.py`)
Formatul `.x86c` combină un **set propriu de micro-instrucțiuni pe octeți (Layer 1)** cu un **container entropic adaptiv fără overhead (Layer 2)**:

1. **Nivelul 1 — Bytecode `X86C` MicroISA (`src/compact_isa.py`)**:
   - **Dicționar static predefinit de simboluri uzuale (cost 0 octeți în antet)**: simbolurile standard C/libc/ASC (`main`, `printf`, `scanf`, `puts`, `atoi`, `memcpy`, `logf`, `sqrtf`, `expf`, `etloop`, `etexit`, `rezultat`, `iesire`, `gata`, `invalid`, `eroare`, `format`, `citire`, `afisare`, `x`, `y`, `n`, `s`, `v` etc.) sunt referite direct prin index de 1 octet. Identificatorii noi sunt deduplicați într-o tabelă compactă cu *front-coding* (prefix comun față de simbolul anterior).
   - **Fuziune de Macro-Instrucțiuni (Idiom Fusion — `718` fuziuni pe setul oficial)**: secvențele canonice de 2–4 instrucțiuni/directive (fără etichetă intermediară) sunt pliate într-un singur micro-opcode `X86C` (de exemplu: `TEXT_GLOBL_MAIN`, `PROLOGUE_FRAME` = `pushl %ebp; movl %esp, %ebp`, `PROLOGUE_CALLEE`, `EPILOGUE_LEAVE_RET` = `leave; ret`, `EPILOGUE_ZERO_RET` = `xorl %eax, %eax; ret`, `EPILOGUE_CALLEE_RET`, `SYSCALL_EXIT0`, `PRINTF_CLEANUP`, `CALL_CLEANUP`, `ZERO_REG`, `CMP_JCC`, `TEST_SELF_JCC`, `LABEL_LONG1`, `LABEL_SPACE`, `LABEL_ASCIZ`).
   - **Micro-Opcode-uri Tipizate pe 1 Octet & Salturi Relative pe Indice de Declarație**: registre împachetate pe 3 biți (`PUSH_REG`, `POP_REG`, `INC_REG`, `DEC_REG`, `ZERO_REG`, `MOV_RR`), accese la cadrul de stivă `%ebp`/`%esp` exprimate în multiplii de cuvânt (`4` octeți), și salturi locale codificate prin `signed_stmt_delta` (distanța în instrucțiuni până la `LabelDef`-ul țintă).
   - **Opcode Universal de Fallback Fără Pierderi**: orice instrucțiune x86-32 validă, orice expresie simbolică arbitrară (codificată în notație poloneză compactă cu întregi ZigZag LEB128) și orice directivă sunt reprezentate exact, garantând **0% pierdere de informație** pe programe complet nevăzute.
   - **Dezasamblor MicroISA integrat (`disassemble_micro_isa` / `--disasm`)**: permite inspectarea directă a micro-instrucțiunilor `X86C`.

2. **Nivelul 2 — Container Adaptiv Multi-Mod de 1 Octet (`src/compact_codec.py`)**:
   - Antet minimal de **1 singur octet**: `0xC8 | mode` (`5` biți magic+versiune `X86C v1`, `3` biți mod container `0..4`).
   - La codificare sunt evaluate determinist 5 moduri standard și este ales cel cu **numărul strict minim de octeți**:
     - `Mode 0 (raw)`: fluxul MicroISA necomprimat (0 octeți framing; câștigă pe programe foarte mici).
     - `Mode 1 (deflate-dict)`: RFC 1951 Raw Deflate (`wbits=-15`, fără cei 6 octeți de wrapper zlib/Adler32!) pre-încălzit cu un dicționar static determinist (`STATIC_X86C_DICT` <= 32 KB) de șabloane MicroISA și vocabular C/x86.
     - `Mode 2 (lzma2-raw)`: filtru LZMA2 brut (`lzma.FORMAT_RAW`, fără antet `.xz`).
     - `Mode 3 (deflate-raw)`: RFC 1951 Raw Deflate fără dicționar extern.
     - `Mode 4 (lzma1-raw)`: filtru LZMA1 range-coded brut (`pb=0`).

---

## Structura Repository-ului

```text
ASC_proiect/
├── README.md                                  # Documentația proiectului, arhitectură, instrucțiuni și benchmark
├── .gitignore                                 # Ignoră doar cache-ul Python (__pycache__, .pytest_cache)
├── Arhitectura Sistemelor de Calcul (ASC) - Proiect 0x00 2026.pdf
├── assembly_to_machine_code.zip               # Arhiva oficială cu cele 90 de programe AT&T x86-32
├── src/                                       # Codul sursă (100% Python 3 Standard Library)
│   ├── __init__.py                            # Exporturi pachet
│   ├── ir.py                                  # Reprezentarea Intermediară (AST: Expr, Operand, Statement, Program)
│   ├── parser.py                              # Parser AT&T x86-32 și serializator determinist format_asm()
│   ├── x86_tables.py                          # Tabelele de opcode-uri x86-32, condiții Jcc/SETcc/CMOVcc, FPU, SSE2
│   ├── encoder.py                             # Asamblorul standard x86-32 multi-pass cu relaxare iterativă
│   ├── elf32.py                               # Generatorul de fișiere obiect relocabile ELF32 (.o)
│   ├── verify_gas.py                          # Verificator automat byte-for-byte față de GNU as --32
│   ├── compact_isa.py                         # Layer 1: Bytecode X86C MicroISA (coder, decoder, disassembler)
│   ├── compact_codec.py                       # Layer 2: Container entropic adaptiv (.x86c) + dicționar static
│   ├── benchmark.py                           # Modul de benchmark și verificare triplă round-trip
│   └── cli.py                                 # Interfața unificată în linie de comandă (CLI)
├── tests/                                     # Programele de intrare și suitele automate de teste
│   ├── asm/                                   # Cele 90 de programe oficiale (1.asm .. 105.asm)
│   ├── synthetic_hidden/                      # 16 programe sintetice dificile (h01.asm .. h16.asm) pentru edge-cases
│   ├── test_parser.py                         # Teste unitare și de echivalență GNU as pentru Parser & IR
│   ├── test_encoder.py                        # Teste byte-for-byte vs GNU as --32 + execuție reală ELF32 (ld / gcc -m32)
│   ├── test_compact.py                        # Teste round-trip fără pierderi, determinism, MicroISA și CLI
│   └── test_hidden_edge_cases.py              # Teste pe cele 16 programe hidden, programe adversariale și audit AST
└── out/                                       # Fișierele generate (cod mașină standard, compact, decodat și raport)
    ├── standard/                              # 90 x .bin (cod brut .text), 90 x .hex (disasm), 90 x .o (ELF32)
    ├── compact/                               # 90 x .x86c (cod mașină compact auto-conținut)
    ├── decoded/                               # 90 x .asm (cod Assembly reconstruit lossless din .x86c)
    └── benchmark_report.md                    # Tabelul complet de benchmark pe toate cele 90 de programe oficiale
```

---

## Cerințe și Instalare

- **Python**: `Python 3.10+` (folosește **exclusiv biblioteca standard Python 3** — nu este necesar `pip install`!).
- **Opțional (doar pentru verificare încrucișată și link-are nativă pe Linux)**: GNU Binutils (`as --32`, `ld -m elf_i386`, `objdump`) și `gcc -m32` (`gcc-multilib` / `libc6-dev-i386`). Codificarea standard și codificarea/decodarea compactă `.x86c` rulează 100% independent, fără a apela niciun utilitar extern.

```bash
git clone https://github.com/chitulescudragos/proiect_ASC.git
cd proiect_ASC
python3 --version
```

---

## Instrucțiuni de Rulare (CLI)

Toate operațiile sunt expuse prin interfața unificată `python3 -m src.cli`:

### 1. Codificare în Cod Mașină Standard x86-32 (`encode-std`)
Generează binarul brut `.text` (`.bin`), obiectul relocabil ELF32 (`.o`) și/sau listarea hexazecimală în stil `objdump` (`.hex`):
```bash
python3 -m src.cli encode-std tests/asm/10.asm \
    -o out/standard/10.bin \
    --elf out/standard/10.o \
    --hex out/standard/10.hex
```
Dacă nu se specifică fișiere de ieșire, afișează direct la `stdout` dezasamblarea hexazecimală cu relocări:
```bash
python3 -m src.cli encode-std tests/asm/1.asm
```

### 2. Link-are și Execuție Reală pe Sistemul de Operare a Obiectelor ELF32 Generate
Fișierele `.o` produse de `src/elf32.py` sunt obiecte ELF32 standard, executabile direct pe Linux:
```bash
# Program cu apeluri de sistem Linux (int $0x80):
ld -m elf_i386 -e main out/standard/8.o -o /tmp/prog8 && /tmp/prog8
# Output: Hello, world!

# Program cu apeluri C standard library (printf, calc pe 64 de biți, idivl):
gcc -m32 -no-pie out/standard/10.o -o /tmp/prog10 && /tmp/prog10
# Output: suma = 37, diferenta = 23, produsul = 210, catul = 4, restul = 2
```

### 3. Codificare în Formatul Compact `X86C` (`encode-compact`) și Inspecție MicroISA (`--disasm`)
```bash
python3 -m src.cli encode-compact tests/asm/10.asm -o out/compact/10.x86c --disasm
```
Exemplu de ieșire:
```text
[encode-compact] 10.asm: asm=679B -> std=206B -> micro_isa=161B -> x86c=90B (mode=deflate-dict, idioms=11, std/x86c=2.29x, asm/x86c=7.54x)

--- X86C MicroISA Disassembly ---
; X86C MicroISA v1 — 161B total (symtab=1B, code=160B, micro_ops=36, x86_stmts=49)
; Custom symbols (0): []
  0001: SEC_DATA                        ; .data
  0002: LABEL_LONG1     x: .long 30
  0005: LABEL_LONG1     y: .long 7
  ...
  009d: PRINTF_CLEANUP  $format, words=7
  00a0: EPILOGUE_ZERO_RET               ; xorl %eax,%eax; ret
```

### 4. Decodificare din Formatul Compact `X86C` înapoi în Assembly AT&T (`decode-compact`)
```bash
python3 -m src.cli decode-compact out/compact/10.x86c -o out/decoded/10.asm
```

### 5. Verificare Automată Byte-for-Byte față de GNU `as --32` și Round-Trip Lossless (`verify`)
Compară secțiunile `.text`, `.data`, `.rodata`, dimensiunea `.bss` și toate intrările de relocare `.rel.*` față de `as --32`, apoi verifică identitatea binară după ciclul complet `.asm -> .x86c -> decoded.asm -> cod mașină standard`:
```bash
# Verificare pe toate cele 90 de programe oficiale:
python3 -m src.cli verify tests/asm

# Verificare pe cele 16 programe sintetice edge-case (simulând setul ascuns de evaluare):
python3 -m src.cli verify tests/synthetic_hidden

# Verificare manuală direct cu objdump față de GNU as --32 pe orice fișier:
as --32 tests/asm/69.asm -o /tmp/gas_69.o
diff -u <(objdump -dr /tmp/gas_69.o | tail -n +4) <(objdump -dr out/standard/69.o | tail -n +4)
```

### 6. Rulare Benchmark și Regenerare Integrală a Artefactelor (`benchmark` & `build-all`)
```bash
# Afișează tabelul Markdown complet de eficiență a stocării:
python3 -m src.cli benchmark tests/asm

# Generează toate fișierele din out/standard/, out/compact/, out/decoded/ și out/benchmark_report.md:
python3 -m src.cli build-all --input tests/asm --zip assembly_to_machine_code.zip --out out
```

### 7. Rularea Suitei Automate de Teste (`21` teste unitare, de integrare, execuție OS și audit AST)
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
Suita verifică automat:
- Parsarea și idempotența `format_asm` pe toate cele **106 programe** (`90` oficiale + `16` sintetice `h01..h16`).
- Echivalența **106/106 byte-for-byte** față de GNU `as --32` (inclusiv SIB `(%esp)`/`(%ebp)`/`(,%eax,8)`, deplasamente la frontieră `-129/-128/127/128`, relaxări în cascadă `rel8 -> rel32` la exact `128` octeți în `h09.asm`, salturi indirecte cu tabele `*table(,%ecx,4)`, FPU x87, SSE/SSE2, UTF-8 și comentarii bloc).
- Link-area și execuția reală pe Linux a obiectelor `.o` generate (`ld -m elf_i386` și `gcc -m32`).
- Decodarea **106/106 fără pierderi** a formatului `.x86c` și generalizarea pe programe adversariale cu directive/simboluri complet noi.
- Audit static pe arborele AST al tuturor fișierelor din `src/` care garantează **zero biblioteci interzise** (`keystone`, `capstone`, `pwntools`, `unicorn`, `llvm` etc.) și **zero apeluri de subprocese** în modulele de parsare/codificare/decodificare.

---

## Rezultate Experimentale & Exemple Reprezentative (`tests/asm`)

Tabelul detaliat pentru fiecare dintre cele **90 de programe oficiale** se găsește în [out/benchmark_report.md](out/benchmark_report.md). Mai jos sunt prezentate câteva exemple reprezentative de pe întreg spectrul de dimensiuni și instrucțiuni:

| Program | Instrucțiuni | Sursă `.asm` | Obiect ELF `.o` | Std `.text` | Std Payload (`.text+.data+.rodata`) | Layer-1 MicroISA | **Compact `.x86c`** | Mod Câștigător | **`Std / .x86c`** | **`ASM / .x86c`** | Round-Trip |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- | ---: | ---: | :---: |
| `1.asm` *(minimal syscall)* | 7 | 168 B | 596 B | 26 B | 26 B | 30 B | **25 B** | `deflate-dict` | **1.04x** | **6.72x** | PASS |
| `7.asm` *(ultra-scurt ALU)* | 8 | 176 B | 572 B | 28 B | 28 B | 16 B | **17 B** | `raw` | **1.65x** | **10.35x** | PASS |
| `8.asm` *(Hello, world! syscall)* | 8 | 249 B | 740 B | 34 B | 49 B | 23 B | **8 B** | `deflate-dict` | **6.12x** | **31.12x** | PASS |
| `10.asm` *(64-bit mul/idiv + printf)* | 26 | 679 B | 1,232 B | 129 B | 206 B | 161 B | **90 B** | `deflate-dict` | **2.29x** | **7.54x** | PASS |
| `68.asm` *(vectori & bucle)* | 67 | 1,439 B | 1,408 B | 214 B | 260 B | 228 B | **160 B** | `deflate-dict` | **1.62x** | **8.99x** | PASS |
| `69.asm` *(numere mari Bernoulli, 157 instr)* | 157 | 3,422 B | 2,372 B | 510 B | 557 B | 580 B | **467 B** | `deflate-dict` | **1.19x** | **7.33x** | PASS |
| `70.asm` *(serie Taylor `exp(x)` în SSE2)* | 44 | 1,024 B | 1,160 B | 170 B | 187 B | 183 B | **153 B** | `deflate-dict` | **1.22x** | **6.69x** | PASS |
| `82.asm` *(date mixte `.word`/`.long`/șiruri)* | 26 | 788 B | 1,140 B | 96 B | 251 B | 244 B | **114 B** | `deflate-dict` | **2.20x** | **6.91x** | PASS |
| `100.asm` *(apeluri CDECL `f`/`g` + validare)* | 39 | 844 B | 1,124 B | 126 B | 175 B | 138 B | **93 B** | `deflate-dict` | **1.88x** | **9.08x** | PASS |
| `104.asm` *(Fibonacci recursiv memoizat)* | 52 | 1,190 B | 1,244 B | 157 B | 236 B | 199 B | **97 B** | `deflate-dict` | **2.43x** | **12.27x** | PASS |
| `105.asm` *(combinări `C(n,k)` DP 2D + `imull` 3-op)* | 62 | 1,346 B | 1,276 B | 185 B | 225 B | 180 B | **134 B** | `deflate-dict` | **1.68x** | **10.04x** | PASS |
| **TOTAL (90 programe oficiale)** | **2,310** | **54,018 B** | **82,808 B** | **7,270 B** | **9,429 B** | **8,833 B** | **6,930 B** | `deflate-dict`: 80, `raw`: 10 | **1.361x** | **7.795x** | **90/90 PASS** |
