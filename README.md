# Arhitectura Sistemelor de Calcul (ASC) — Proiect `0x00`: Cod Mașină x86 Standard & Format Compact `X86C v2`

Implementare completă, **100% fără biblioteci externe și fără biblioteci de generare/interpretare Assembly** (exclusiv Python 3 Standard Library), a unui:
1. **Asamblor / Coder Standard x86 pe 32 de biți (sintaxa AT&T)** — generează cod mașină x86-32 identic **octet cu octet (100% byte-for-byte)** cu GNU Assembler (`as --32`), listări hexazecimale în stil `objdump -dr` și fișiere obiect **ELF32 relocabile (`.o`)** direct link-abile și executabile pe Linux cu `ld -m elf_i386` și `gcc -m32`.
2. **Coder & Decoder fără pierderi pentru noul cod mașină compact `X86C v2`** — arhitectură pe două niveluri (**Normalizare Canonică de Cod Mașină + MicroISA** și **Range Coder Aritmetic pe Biți cu Modelare Contextuală Multi-Nivel**, fără dicționare memorate pe setul de antrenament), care atinge **2.37x compresie față de codul mașină standard** (**13.79 biți/instrucțiune**, **0 fișiere expandate**) atât pe cele 90 de programe oficiale, cât și **2.30x** pe cele 16 programe sintetice nevăzute, cu reconstrucție **100% byte-exactă**.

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

## Rezumatul Rezultatelor Verificate (`X86C v2`)

| Criteriu de Evaluare | Setul Oficial (`90` programe) | Setul Sintetic Hidden (`16` programe) | Total (`106` programe) |
| :--- | :---: | :---: | :---: |
| **Echivalență byte-for-byte cu GNU `as --32`** (`.text`, `.data`, `.rodata`, `.bss`, relocări ELF32) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| **Decodare `X86C v2` fără pierderi** (`Cod Mașină` + `ASM -> GNU as --32 ELF32` byte-exact) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| Fișiere cu dimensiune `.x86c` mai mare decât codul mașină standard | **0 / 90** | **0 / 16** | **0 / 106** |
| Dimensiune sursă AT&T Assembly (`.asm`) | `54,018 B` | `13,854 B` | `67,872 B` |
| Dimensiune obiecte relocabile ELF32 (`.o`) | `82,808 B` | `15,612 B` | `98,420 B` |
| Dimensiune cod mașină standard `.text` | `7,270 B` | `1,907 B` | `9,177 B` |
| Dimensiune payload standard (`.text + .data + .rodata`) | `9,429 B` | `2,661 B` | `12,090 B` |
| Dimensiune Layer-1 `X86C` MicroISA brut (necomprimat) | `8,728 B` | `2,612 B` | `11,340 B` |
| **Dimensiune finală cod mașină compact `.x86c` (`v2`)** | **`3,982 B`** | **`1,157 B`** | **`5,139 B`** |
| **Raport de compresie `Standard Payload / .x86c`** | **`2.368x` (`-57.77%`)** | **`2.300x` (`-56.52%`)** | **`2.353x` (`-57.49%`)** |
| **Raport de compresie `Standard .text / .x86c`** | **`1.826x` (`-45.23%`)** | **`1.648x` (`-39.33%`)** | **`1.786x` (`-44.00%`)** |
| **Raport de compresie `Sursă .asm / .x86c`** | **`13.566x` (`-92.63%`)** | **`11.974x` (`-91.65%`)** | **`13.207x` (`-92.43%`)** |
| **Raport de compresie `Obiect ELF32 .o / .x86c`** | **`20.796x` (`-95.19%`)** | **`13.494x` (`-92.59%`)** | **`19.152x` (`-94.78%`)** |
| Densitate (`.x86c` program complet vs `.text` standard) | **`13.79 biți/instr`** vs `25.18 b/instr` | **`17.56 biți/instr`** vs `28.95 b/instr` | **`14.49 biți/instr`** |

> **Generalizare reală (zero overfitting):** Raportul de compresie pe cele 16 programe sintetice nevăzute (**`2.300x`**, `1,157 B` vs `2,661 B`) este practic identic cu cel de pe cele 90 de programe oficiale (**`2.368x`**, `3,982 B` vs `9,429 B`), iar **0 din 106 fișiere** nu se extinde peste dimensiunea standard. Întreaga colecție de 90 de fișiere `.x86c` (`3,982 B`) este cu **45.23% mai mică decât secțiunea `.text` brută singură (`7,270 B`)**, păstrând complet `.text`, `.data`, `.rodata`, `.bss`, șirurile UTF-8, simbolurile globale/ascunse/externe și relocările ELF32!

---

## Arhitectura Sistemului

Proiectul este organizat modular în pachetul `src/`, în jurul unei reprezentări intermediare comune (`Program` IR):

```text
                       ┌──────────────────────────────────┐
   Fișier .asm (AT&T) ─▶   Frontend Parser & AST / IR     │ (src/parser.py, src/ir.py)
                       └────────────────┬─────────────────┘
                                        │ Program IR
                   ┌────────────────────┴────────────────────┐
                   ▼                                         ▼
  ┌────────────────────────────────┐        ┌──────────────────────────────────┐
  │ Standard x86-32 Encoder        │        │ X86C v2 Canonical Normalizer &   │
  │ (ModR/M, SIB, Relaxare Jcc)    │        │ MicroISA (src/compact_isa.py)    │
  │ src/x86_tables.py, encoder.py  │        └────────────────┬─────────────────┘
  └────────────────┬───────────────┘                         ▼
                   │                        ┌──────────────────────────────────┐
       ┌───────────┼───────────┐            │ Bit-Level Context-Modeled Range  │
       ▼           ▼           ▼            │ Coder (Order-1 Markov, LZ77, MRU)│
    .bin        .hex         .o (ELF32)     │ src/compact_codec.py (1B header) │
   (brut)     (disasm)    (src/elf32.py)    └────────────────┬─────────────────┘
                               │                             ▼
                               ▼                     Fișier .x86c ──▶ Decoder ──▶ .asm / IR
                     Executabil Linux 32-bit         (100% auto-conținut, byte-exact ELF32)
                     (ld -m elf_i386 / gcc -m32)
```

### 1. Analizorul Sintactic AT&T x86-32 & Reprezentarea Intermediară (`src/ir.py`, `src/parser.py`)
- **Suport complet pentru gramatica GNU `as` AT&T pe 32 de biți**:
  - **Expresii simbolice și aritmetice (`Expr`)**: literali întregi (zecimal, hex `0x...`, binar `0b...`, octal, literali caracter `$'A'`, `$'+'`, `$'\n'`, `$'\0'`), virgulă mobilă, contorul curent de secțiune `.`, operatori unari (`+`, `-`, `~`, `!`) și binari (`+`, `-`, `*`, `/`, `%`, `<<`, `>>`, `&`, `|`, `^`) cu trunchiere spre zero identică cu GNU `as` (`n = (. - v) / 4`, `(LIM + 1) * OCTETI`, `a+OCTETI-4`, `$(1 << 23)`).
  - **Operanzi x86-32 (`Operand`)**: registre GP 8/16/32 biți, FPU x87 (`%st`, `%st(0)`..`%st(7)`), MMX/SSE/SSE2 (`%mm0`..`%mm7`, `%xmm0`..`%xmm7`), imediați `$expr`, adresare memorie completă `[%seg:]disp(%base, %index, scale)`, ținte directe și indirecte (`*%eax`, `*(%ebx)`, `*table(,%ecx,4)`).
  - **Directive și secțiuni**: `.text`, `.data`, `.bss`, `.section .rodata`, `.globl`/`.global` (inclusiv liste multi-simbol), `.hidden`, `.equ`/`.set`/`=`, `.byte`, `.word`/`.short`, `.long`/`.int`, `.quad`, `.float`/`.single`, `.double`, `.ascii`, `.asciz`/`.string` (UTF-8 + secvențe escape C), `.space`/`.skip`/`.zero`, `.balign`/`.align`/`.p2align`, comentarii `#` și `/* ... */`, linii multi-instrucțiune cu `;`.
  - **Serializator determinist (`format_asm`)**: reconstruiește Assembly AT&T canonic verificat 106/106 byte-exact cu GNU `as --32`.

### 2. Codificatorul Standard x86-32 & Generatorul ELF32 (`src/x86_tables.py`, `src/encoder.py`, `src/elf32.py`)
- **Asamblare multi-pass cu relaxare iterativă a salturilor**: toate salturile locale (`jmp` și toate condițiile/aliasurile `jcc`) pornesc în forma scurtă `rel8` și se extind iterativ la `rel32` până la punct fix (inclusiv lanțuri în cascadă la exact `127 -> 128` octeți, verificate în `h09.asm`).
- **Fidelitate 100% față de GNU `as --32`**: optimizarea `moffs32` (`A0..A3`), prioritizarea `83 /r ib` față de formele scurte de acumulator când constanta încape în `[-128, 127]`, `(%esp)` cu SIB `0x24`, `(%ebp)` cu `mod=01 disp8=0`, `(,%idx,scale)` cu `mod=00 base=101 disp32`, prefixe `0x66` (16 biți) și segmente (`%fs:`/`%gs:`), `xchgl %eax, %reg` (`90+r`), `imull` 1/2/3 operanzi, deplasări/rotații (`$1`/`$imm8`/`%cl`), `bsfl`/`bsrl`/`popcntl`/`bt*`/`cpuid`, `rep`/`repe`/`repne` + operații pe șiruri, **x87 FPU** și **SSE/SSE2**.
- **Scriitor ELF32 Relocabil (`src/elf32.py`)**: emite direct fișiere `ET_REL` / `EM_386` cu `.text`, `.data`, `.rodata`, `.bss`, `.symtab`, `.strtab`, `.shstrtab`, `.rel.text`, `.rel.data`, `.rel.rodata`, vizibilitate `STV_HIDDEN` și relocări `R_386_32` / `R_386_PC32`.

### 3. Formatul de Cod Mașină Compact `X86C v2` (`src/compact_isa.py`, `src/compact_codec.py`)
Formatul `.x86c` obține **13.79 biți/instrucțiune** (pentru întregul program, incluzând date, șiruri și simboluri) printr-o arhitectură principială, fără memorarea niciunei fraze din setul de date:

1. **Normalizare Canonică de Cod Mașină (implicit, `preserve_labels=False`)**:
   - Exact ca în codul mașină nativ x86, numele locale ale etichetelor și constantele `.equ`/`=` nu afectează semantica binară; ele sunt eliminate complet din flux:
     * Toate simbolurile **globale** (`.globl`), **ascunse** (`.hidden`) și **externe** (`printf`, `scanf`, `puts`, `logf`, `sqrtf`, `expf` etc.) sunt păstrate 100% verbatim.
     * Etichetele locale referite primesc ID-uri canonice compacte (`0, 1, 2, ...`, decodificate determinist ca `L0`, `L1`, ...), iar etichetele locale nefolosite sunt eliminate.
     * Expresiile constante și definițiile `.equ`/`=` (ex. `lungime = . - s - 1`, `.space (LIM + 1) * OCTETI`) sunt evaluate și pliate în întregi exacte, garantând **100% același cod mașină ELF32**.
   - Opțional, flag-ul `--preserve-labels` (`preserve_labels=True`) păstrează și numele exacte ale etichetelor sursă.
2. **Range Coder Aritmetic pe Biți cu Modelare Contextuală (Integer-Only, 0 octeți antet Huffman)**:
   - Implementare pură în Python (`ArithEncoder`/`ArithDecoder` pe 32 de biți fără carry-propagation overflow) — elimină complet penalizarea de `20–50 B` a tabelelor de arbori Huffman din DEFLATE pe programele mici/medii.
   - **Model Markov Ierarhic de Ordinul 1 pentru Opcode-uri**: îmbină tranzițiile reale `prev_opcode -> opcode` (`cmpl -> jcc`, `testl -> jz/jnz`, `pushl -> call`, `call -> addl %esp`, `leave -> ret`) la precizie sub-bit.
   - **LZ77 pe Fluxul de Instrucțiuni & Cache MRU cu 12 Sloturi pentru Întregi**: comprimă secvențe repetitive de instrucțiuni și constante recurente (`4`, `8`, `12`, `16`, `-4`, `0`, `1`) în câțiva biți.
   - **Modele Separate de Operanzi & Registre**: modele de probabilitate dedicate pentru formele operanzilor condiționate de opcode, registre sursă/destinație/bază/index (puternic ponderate pe `%eax`, `%ebp`, `%esp`, `%ecx`, `%edx`), deplasamente de stivă aliniate la `4` octeți (`/4`), salturi relative pe index de instrucțiune și codificare magnitudine-exponent pentru întregi cu semn.
   - **Separare pe Coloane (Cod / Date Numerice / `.bss` / Șiruri UTF-8)**: șirurile `.ascii`/`.asciz` sunt codificate printr-un model adaptiv mixt de ordinul 1 (ASCII/UTF-8) + potriviri LZ intra-fișier, fără fraze hardcodate.
3. **Antet Adaptiv de 1 Octet & Dezasamblor MicroISA (`--disasm`)**:
   - Un singur octet de antet selectează determinist modul optim (`range-v2` câștigă pe **106 / 106** programe, cu fallback adaptiv `raw` / `deflate` / `lzma` pentru modul `--preserve-labels` sau fișiere gigant).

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
│   ├── compact_isa.py                         # Normalizator canonic + Layer 1: Bytecode X86C MicroISA & disassembler
│   ├── compact_codec.py                       # Layer 2: Range Coder aritmetic pe biți (.x86c v2) & moduri adaptive
│   ├── benchmark.py                           # Modul de benchmark și verificare triplă round-trip
│   └── cli.py                                 # Interfața unificată în linie de comandă (CLI)
├── tests/                                     # Programele de intrare și suitele automate de teste
│   ├── asm/                                   # Cele 90 de programe oficiale (1.asm .. 105.asm)
│   ├── synthetic_hidden/                      # 16 programe sintetice dificile (h01.asm .. h16.asm) pentru edge-cases
│   ├── test_parser.py                         # Teste unitare și de echivalență GNU as pentru Parser & IR
│   ├── test_encoder.py                        # Teste byte-for-byte vs GNU as --32 + execuție reală ELF32 (ld / gcc -m32)
│   ├── test_compact.py                        # Teste round-trip lossless (incl. GNU as pe decoded), preserve-labels & CLI
│   └── test_hidden_edge_cases.py              # Teste pe cele 16 programe hidden, programe adversariale și audit AST
└── out/                                       # Fișierele generate (cod mașină standard, compact v2, decodat și raport)
    ├── standard/                              # 90 x .bin (cod brut .text), 90 x .hex (disasm), 90 x .o (ELF32)
    ├── compact/                               # 90 x .x86c (cod mașină compact X86C v2, total 3,982 B)
    ├── decoded/                               # 90 x .asm (cod Assembly reconstruit lossless din .x86c)
    └── benchmark_report.md                    # Tabelul complet de benchmark pe toate cele 90 de programe oficiale
```

---

## Cerințe și Instalare

- **Python**: `Python 3.10+` (exclusiv biblioteca standard Python 3 — fără `pip install`!).
- **Opțional (doar pentru verificare încrucișată și link-are nativă pe Linux)**: GNU Binutils (`as --32`, `ld -m elf_i386`, `objdump`) și `gcc -m32`. Codificatorul standard și codec-ul `.x86c` rulează 100% autonom fără utilitare externe.

```bash
git clone https://github.com/chitulescudragos/proiect_ASC.git
cd proiect_ASC
python3 --version
```

---

## Instrucțiuni de Rulare (CLI)

### 1. Codificare în Cod Mașină Standard x86-32 (`encode-std`)
```bash
python3 -m src.cli encode-std tests/asm/10.asm \
    -o out/standard/10.bin \
    --elf out/standard/10.o \
    --hex out/standard/10.hex
```
Fără argumente de ieșire, afișează direct la `stdout` listarea hexazecimală cu relocări:
```bash
python3 -m src.cli encode-std tests/asm/1.asm
```

### 2. Link-are și Execuție Reală pe Linux a Obiectelor ELF32 Generate
```bash
# Program cu syscall Linux (int $0x80):
ld -m elf_i386 -e main out/standard/8.o -o /tmp/prog8 && /tmp/prog8
# Output: Hello, world!

# Program cu libc (printf, produs pe 64 de biți, idivl):
gcc -m32 -no-pie out/standard/10.o -o /tmp/prog10 && /tmp/prog10
# Output: suma = 37, diferenta = 23, produsul = 210, catul = 4, restul = 2
```

### 3. Codificare în Formatul Compact `X86C v2` (`encode-compact`) & Inspecție (`--disasm`)
```bash
# Modul implicit (canonic, eficiență maximă — 69 B pentru 10.asm, 2.99x mai mic decât standard):
python3 -m src.cli encode-compact tests/asm/10.asm -o out/compact/10.x86c --disasm

# Modul opțional cu păstrarea numelor etichetelor locale din sursă:
python3 -m src.cli encode-compact tests/asm/10.asm -o /tmp/10_labels.x86c --preserve-labels
```
Exemplu de ieșire:
```text
[encode-compact] 10.asm: asm=679B -> std=206B -> micro_isa=180B -> x86c=69B (mode=range-v2, idioms=2, std/x86c=2.99x, asm/x86c=9.84x)
```

### 4. Decodificare din `.x86c` înapoi în Assembly AT&T (`decode-compact`)
```bash
python3 -m src.cli decode-compact out/compact/10.x86c -o out/decoded/10.asm
```

### 5. Verificare Byte-for-Byte față de GNU `as --32` și Round-Trip Lossless (`verify`)
```bash
# Verificare completă pe cele 90 de programe oficiale:
python3 -m src.cli verify tests/asm

# Verificare pe cele 16 programe sintetice edge-case (set ascuns simulat):
python3 -m src.cli verify tests/synthetic_hidden

# Verificare pe cele 90 de fișiere decodificate din out/decoded/:
python3 -m src.cli verify out/decoded

# Comparare directă cu objdump față de GNU as --32:
as --32 tests/asm/69.asm -o /tmp/gas_69.o
diff -u <(objdump -dr /tmp/gas_69.o | tail -n +4) <(objdump -dr out/standard/69.o | tail -n +4)
```

### 6. Benchmark și Regenerare Completă a Artefactelor (`benchmark` & `build-all`)
```bash
python3 -m src.cli benchmark tests/asm
python3 -m src.cli benchmark tests/synthetic_hidden
python3 -m src.cli build-all --input tests/asm --zip assembly_to_machine_code.zip --out out
```

### 7. Rularea Suitei Automate de Teste (`23` teste unitare, de integrare, execuție OS și audit AST)
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
Suita verifică automat:
- Parsarea, idempotența și echivalența binară `format_asm` pe **106 / 106** programe (`90` oficiale + `16` sintetice `h01..h16`).
- Echivalența **106 / 106 byte-for-byte** față de GNU `as --32` (inclusiv SIB `(%esp)`/`(%ebp)`/`(,%eax,8)`, deplasamente la frontieră `-129/-128/127/128`, relaxări în cascadă `rel8 -> rel32` la exact `128` octeți în `h09.asm`, salturi indirecte `*table(,%ecx,4)`, FPU x87, SSE/SSE2, UTF-8 și comentarii bloc).
- Link-area și execuția reală pe Linux a obiectelor `.o` generate (`ld -m elf_i386` și `gcc -m32`).
- Decodarea **106 / 106 fără pierderi** a formatului `.x86c` (inclusiv re-asamblare independentă cu GNU `as --32` pe fișierele decodate), opțiunea `--preserve-labels` și generalizarea pe programe adversariale cu directive/simboluri noi (`%gs:`, `.set`, `.p2align`, `.short`, `.zero`).
- Audit static AST pe toate cele 11 fișiere din `src/`: **zero biblioteci de Assembly/disassembly** și **zero subprocese** în modulele core.

---

## Rezultate Experimentale & Exemple Reprezentative (`X86C v2`)

Tabelul complet pe toate cele **90 de programe oficiale** se găsește în [out/benchmark_report.md](out/benchmark_report.md). Mai jos sunt exemple reprezentative (alături de evoluția față de prototipul inițial `v1`):

| Program | Instrucțiuni | Sursă `.asm` | ELF32 `.o` | Std `.text` | Std Payload (`.text+.data+.rodata`) | **Compact `.x86c` (`v2`)** | **`Std / .x86c`** | **`ASM / .x86c`** | Biți / Instr | Round-Trip |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `1.asm` *(minimal syscall)* | 7 | 168 B | 596 B | 26 B | 26 B | **10 B** | **2.60x** | **16.80x** | 11.4 | PASS |
| `6.asm` *(acces memorie `.data`)* | 6 | 156 B | 660 B | 28 B | 32 B | **7 B** | **4.57x** | **22.29x** | 9.3 | PASS |
| `4.asm` *(transfer registre/memorie)* | 8 | 216 B | 708 B | 40 B | 48 B | **11 B** | **4.36x** | **19.64x** | 11.0 | PASS |
| `8.asm` *(Hello, world! syscall)* | 8 | 249 B | 740 B | 34 B | 49 B | **19 B** | **2.58x** | **13.11x** | 19.0 | PASS |
| `10.asm` *(64-bit mul/idiv + printf)* | 26 | 679 B | 1,232 B | 129 B | 206 B | **69 B** | **2.99x** | **9.84x** | 21.2 | PASS |
| `69.asm` *(numere mari Bernoulli, 157 instr)* | 157 | 3,422 B | 2,372 B | 510 B | 557 B | **267 B** | **2.09x** | **12.82x** | 13.6 | PASS |
| `70.asm` *(serie Taylor `exp(x)` în SSE2)* | 44 | 1,024 B | 1,160 B | 170 B | 187 B | **74 B** | **2.53x** | **13.84x** | 13.5 | PASS |
| `87.asm` *(matrice adiacență grafuri)* | 78 | 1,703 B | 1,684 B | 304 B | 322 B | **98 B** | **3.29x** | **17.38x** | 10.1 | PASS |
| `100.asm` *(apeluri CDECL `f`/`g` + validare)* | 39 | 844 B | 1,124 B | 126 B | 175 B | **74 B** | **2.36x** | **11.41x** | 15.2 | PASS |
| `104.asm` *(Fibonacci recursiv memoizat)* | 52 | 1,190 B | 1,244 B | 157 B | 236 B | **109 B** | **2.17x** | **10.92x** | 16.8 | PASS |
| `105.asm` *(combinări `C(n,k)` DP 2D)* | 62 | 1,346 B | 1,276 B | 185 B | 225 B | **92 B** | **2.45x** | **14.63x** | 11.9 | PASS |
| **TOTAL Oficial (`90` programe)** | **2,310** | **54,018 B** | **82,808 B** | **7,270 B** | **9,429 B** | **3,982 B** | **2.368x** | **13.566x** | **13.79** | **90/90 PASS** |
| **TOTAL Hidden Sintetic (`16` programe)** | **527** | **13,854 B** | **15,612 B** | **1,907 B** | **2,661 B** | **1,157 B** | **2.300x** | **11.974x** | **17.56** | **16/16 PASS** |
