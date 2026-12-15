# Arhitectura Sistemelor de Calcul (ASC) — Proiect `0x00`: Cod Mașină x86 Standard & Format Compact `X86C v3`

Implementare completă, **100% fără biblioteci externe și fără biblioteci de generare/interpretare Assembly** (exclusiv Python 3 Standard Library), a unui:
1. **Asamblor / Coder Standard x86 pe 32 de biți (sintaxa AT&T)** — generează cod mașină x86-32 identic **octet cu octet (100% byte-for-byte)** cu GNU Assembler (`as --32`), listări hexazecimale în stil `objdump -dr` și fișiere obiect **ELF32 relocabile (`.o`)** direct link-abile și executabile pe Linux cu `ld -m elf_i386` și `gcc -m32`.
2. **Coder & Decoder fără pierderi pentru noul cod mașină compact `X86C v3`** — arhitectură pe două niveluri (**Normalizare Canonică de Cod Mașină + MicroISA** și **Range Coder Aritmetic pe Biți cu 4 Piloni de Modelare Contextuală Generală + Container Anti-Regresie**, fără fraze memorate pe setul de antrenament), care atinge **2.472x compresie față de codul mașină standard** (**13.21 biți/instrucțiune**, **0 fișiere expandate**) pe cele 90 de programe oficiale și **2.478x** (**16.30 biți/instrucțiune**) pe cele 16 programe sintetice nevăzute, cu reconstrucție **100% byte-exactă**.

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

## Rezumatul Rezultatelor Verificate (`X86C v3`)

| Criteriu de Evaluare | Setul Oficial (`90` programe) | Setul Sintetic Hidden (`16` programe) | Total (`106` programe) |
| :--- | :---: | :---: | :---: |
| **Echivalență byte-for-byte cu GNU `as --32`** (`.text`, `.data`, `.rodata`, `.bss`, relocări ELF32) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| **Decodare `X86C v3` fără pierderi** (`Cod Mașină` + `ASM -> GNU as --32 ELF32` byte-exact) | **90 / 90 (100%)** | **16 / 16 (100%)** | **106 / 106 (100%)** |
| Regresii față de `v2` / Fișiere expandate peste standard | **0 / 90** | **0 / 16** | **0 / 106** |
| Dimensiune sursă AT&T Assembly (`.asm`) | `54,018 B` | `13,854 B` | `67,872 B` |
| Dimensiune obiecte relocabile ELF32 (`.o`) | `82,808 B` | `15,612 B` | `98,420 B` |
| Dimensiune cod mașină standard `.text` | `7,270 B` | `1,907 B` | `9,177 B` |
| Dimensiune payload standard (`.text + .data + .rodata`) | `9,429 B` | `2,661 B` | `12,090 B` |
| Dimensiune Layer-1 `X86C` MicroISA brut (necomprimat) | `8,728 B` | `2,612 B` | `11,340 B` |
| Dimensiune anterioară `.x86c` (`v1` → `v2`) | `6,930 B` → `3,982 B` | `2,569 B` → `1,157 B` | `9,499 B` → `5,139 B` |
| **Dimensiune finală cod mașină compact `.x86c` (`v3`)** | **`3,814 B`** | **`1,074 B`** | **`4,888 B`** |
| **Raport de compresie `Standard Payload / .x86c`** | **`2.472x` (`-59.55%`)** | **`2.478x` (`-59.64%`)** | **`2.473x` (`-59.57%`)** |
| **Raport de compresie `Standard .text / .x86c`** | **`1.906x` (`-47.54%`)** | **`1.776x` (`-43.68%`)** | **`1.877x` (`-46.74%`)** |
| **Raport de compresie `Sursă .asm / .x86c`** | **`14.163x` (`-92.94%`)** | **`12.899x` (`-92.25%`)** | **`13.885x` (`-92.80%`)** |
| **Raport de compresie `Obiect ELF32 .o / .x86c`** | **`21.712x` (`-95.39%`)** | **`14.536x` (`-93.12%`)** | **`20.135x` (`-95.03%`)** |
| Densitate (`.x86c` program complet vs `.text` standard) | **`13.21 biți/instr`** vs `25.18 b/instr` | **`16.30 biți/instr`** vs `28.95 b/instr` | **`13.78 biți/instr`** |

> **Generalizare reală (zero overfitting):** Raportul de compresie pe cele 16 programe sintetice nevăzute (**`2.478x`**, `1,074 B` vs `2,661 B`, `-59.64%`) este **chiar mai mare** decât pe cele 90 de programe oficiale (**`2.472x`**, `3,814 B` vs `9,429 B`, `-59.55%`), cu **0 regresii față de `v2`** și **0 fișiere expandate din 106**. Întreaga colecție de 90 de fișiere `.x86c` (`3,814 B`) este cu **47.54% mai mică decât secțiunea `.text` brută singură (`7,270 B`)**, păstrând complet `.text`, `.data`, `.rodata`, `.bss`, șirurile UTF-8, simbolurile globale/ascunse/externe și relocările ELF32!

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
  │ Standard x86-32 Encoder        │        │ X86C v3 Canonical Normalizer &   │
  │ (ModR/M, SIB, Relaxare Jcc)    │        │ MicroISA (src/compact_isa.py)    │
  │ src/x86_tables.py, encoder.py  │        └────────────────┬─────────────────┘
  └────────────────┬───────────────┘                         ▼
                   │                        ┌──────────────────────────────────┐
       ┌───────────┼───────────┐            │ Bit-Level Range Coder X86C v3    │
       ▼           ▼           ▼            │ (4 Piloni: Markov-16, PPM UTF-8, │
    .bin        .hex         .o (ELF32)     │  Dataflow/LIFO, Template LZ77)   │
   (brut)     (disasm)    (src/elf32.py)    │ src/compact_codec.py (anti-regr) │
                               │            └────────────────┬─────────────────┘
                               ▼                             ▼
                     Executabil Linux 32-bit         Fișier .x86c ──▶ Decoder ──▶ .asm / IR
                     (ld -m elf_i386 / gcc -m32)     (100% auto-conținut, byte-exact ELF32)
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

### 3. Formatul de Cod Mașină Compact `X86C v3` (`src/compact_isa.py`, `src/compact_codec.py`)
Formatul `.x86c` atinge **13.21 biți/instrucțiune** (întregul program: cod + date + șiruri + simboluri) printr-o arhitectură generală, fără memorarea niciunei fraze din setul de date, bazată pe normalizare canonică + **4 piloni de compresie aritmetică pe biți** și **garanție matematică anti-regresie**:

1. **Normalizare Canonică de Cod Mașină (implicit, `preserve_labels=False`)**:
   - Simbolurile **globale** (`.globl`), **ascunse** (`.hidden`) și **externe** (`printf`, `scanf`, `puts`, `logf`, `sqrtf`, `expf` etc.) sunt păstrate 100% verbatim; etichetele locale referite primesc ID-uri canonice (`L0`, `L1`, ...), etichetele nefolosite sunt eliminate, iar constantele `.equ`/`=` și expresiile pure sunt pliate exact (garantând **100% același cod mașină ELF32**). Flag-ul `--preserve-labels` rămâne disponibil opțional.
2. **Pilonul 1 — Flux `.text` fără etichete redundante & 16 contexte Markov**:
   - Elimină opcode-urile de etichetă locală pentru salturile pure intra-`.text`, codificând țintele direct prin pool MRU de 12 sloturi + delta relativ cu semn pe instrucțiuni; introduce 16 contexte Markov (inclusiv `_V3_CTX_RET`, `_V3_CTX_EXIT`, `_V3_CTX_PROLOGUE`), promovează `ret` și `decl %r; jne` în opcode-uri „hot”, condiționează `cc4` de tipul comparației precedente (`cmpl`/`testl`/`ucomis*`) și `movl_form` de contextul precedent.
3. **Pilonul 2 — Model General PPM de Ordin 2/1 pentru Șiruri `.rodata` UTF-8**:
   - `V3PPMCharModel` bazat exclusiv pe fonotactica generală latină/română/engleză și sintaxă C, codificare compactă pentru diacritice UTF-8 pe 2 octeți (`ăâîșțĂÂÎȘȚ`), tokenizare ISO C pentru specificatori `printf` (`%d`, `%u`, `%ld`, `%s`, `\n` etc.) și poartă LZ activată doar când istoricul depășește `8 B`.
4. **Pilonul 3 — Dataflow Registre, Stivă Shadow LIFO pentru `popl`, Imediați pe Roluri & `.data` Adaptiv**:
   - Predicție RAW `last_reg32` (inclusiv rezultat implicit `%eax` după `call`/`mull`/`divl`/`cltd`), stivă shadow LIFO pe `%esp` care prezice `popl` în ~1 bit, 4 modele dedicate de imediați după rol (`cmp`/`arith`/`mov`/`disp`) + model de deplasări, și codificare adaptivă cu 4 moduri (Raw / Delta / Stride Constant / RLE) pentru vectorii numerici `.data` + IEEE-754 pe biți.
5. **Pilonul 4 — Template LZ77 Parametrizat, `StickyAdaptiveModel` & Container Anti-Regresie Compatibil Invers**:
   - Indicator compact pentru `.globl main`, potriviri LZ77 parametrizate pe șabloane de instrucțiuni (cu 1 operand modificat), localitate pe simboluri de date (`{same, +1, -1, other}`), etichetă de 2 biți `10` fără octet suplimentar pentru `range-v3` (`HEADER_MAGIC_V3 = 0xD8`), selecție deterministă strict minimă între `v3`, `v2` și fallback-uri (garantând `len(v3) <= len(v2)` pe **100%** din fișiere) + compatibilitate inversă completă în decodor pentru fișiere `v1`, `v2` și `v3` + API de profilare `profile_compact_bits()` pe 8 categorii.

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
│   ├── compact_codec.py                       # Layer 2: Range Coder X86C v3 (4 piloni, anti-regresie, profilare biți)
│   ├── benchmark.py                           # Modul de benchmark și verificare triplă round-trip
│   ├── cli.py                                 # Interfața unificată în linie de comandă (CLI)
│   └── web_ui.py                              # Interfață Web locală offline cu „Defalcare pe biți” (0 dependențe)
├── tests/                                     # Programele de intrare și suitele automate de teste
│   ├── asm/                                   # Cele 90 de programe oficiale (1.asm .. 105.asm)
│   ├── synthetic_hidden/                      # 16 programe sintetice dificile (h01.asm .. h16.asm) pentru edge-cases
│   ├── test_parser.py                         # Teste unitare și de echivalență GNU as pentru Parser & IR
│   ├── test_encoder.py                        # Teste byte-for-byte vs GNU as --32 + execuție reală ELF32 (ld / gcc -m32)
│   ├── test_compact.py                        # Teste v3, compatibilitate v1/v2/v3, anti-regresie, profilare biți & CLI
│   ├── test_hidden_edge_cases.py              # Teste pe cele 16 programe hidden, programe adversariale și audit AST
│   └── test_web_ui.py                         # Teste end-to-end HTTP/JSON pentru serverul Web UI local & bit breakdown
└── out/                                       # Fișierele generate (cod mașină standard, compact v3, decodat și raport)
    ├── standard/                              # 90 x .bin (cod brut .text), 90 x .hex (disasm), 90 x .o (ELF32)
    ├── compact/                               # 90 x .x86c (cod mașină compact X86C v3, total 3,814 B)
    ├── decoded/                               # 90 x .asm (cod Assembly reconstruit lossless din .x86c)
    └── benchmark_report.md                    # Tabelul complet de benchmark pe toate cele 90 de programe oficiale
```

---

## Cerințe și Instalare

- **Python**: `Python 3.10+` (exclusiv biblioteca standard Python 3 — fără `pip install`!).
- **Opțional (doar pentru verificare încrucișată și link-are nativă pe Linux)**: GNU Binutils (`as --32`, `ld -m elf_i386`, `objdump`) și `gcc -m32`. Codificatorul standard, codec-ul `.x86c` și Web UI rulează 100% autonom fără utilitare externe.

```bash
git clone https://github.com/chitulescudragos/proiect_ASC.git
cd proiect_ASC
python3 --version
```

---

## Instrucțiuni de Rulare (CLI & Web UI)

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

### 3. Codificare în Formatul Compact `X86C v3` (`encode-compact`) & Inspecție (`--disasm`)
```bash
# Modul implicit (canonic, eficiență maximă — 66 B pentru 10.asm, 3.12x mai mic decât standard):
python3 -m src.cli encode-compact tests/asm/10.asm -o out/compact/10.x86c --disasm

# Modul opțional cu păstrarea numelor etichetelor locale din sursă:
python3 -m src.cli encode-compact tests/asm/10.asm -o /tmp/10_labels.x86c --preserve-labels
```
Exemplu de ieșire:
```text
[encode-compact] 10.asm: asm=679B -> std=206B -> micro_isa=180B -> x86c=66B (mode=range-v3, idioms=2, std/x86c=3.12x, asm/x86c=10.29x)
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

### 7. Interfață Web Locală (Offline, Zero Dependențe)
Pentru utilizare interactivă direct din browser (fără pachete externe și fără internet), porniți serverul local:
```bash
python3 -m src.cli ui
# sau direct:
python3 -m src.web_ui --host 127.0.0.1 --port 8000 --no-browser
```
Apoi deschideți `http://127.0.0.1:8000` (se deschide automat fără `--no-browser`). Interfața în limba română oferă 3 tab-uri:
- **Codare (`.asm` → Standard + `.x86c`)**: drag & drop / selecție fișier sau oricare dintre cele 106 programe incluse, editor AT&T, carduri comparative în **octeți și biți**, panoul vizual **„Defalcare pe biți”** (bară stivuită + tabel pe 8 categorii: *Opcode-uri `.text`*, *Șiruri `.rodata`*, *Date & `.bss`*, *Constante imediate*, *Registre*, *Memorie & stivă*, *Simboluri & salturi*, *Antet & flush* + comparație `v2 vs v3`), descărcare `.x86c`/`.o`/`.bin` și trimitere directă la Decoder.
- **Decodare (`.x86c` → `.asm` + Verificare)**: încărcare de pe disc a oricărui `.x86c` (inclusiv din `out/compact/`), reconstrucție AT&T `.asm`, verificare live byte-for-byte față de sursa originală și descărcare `.asm`/`.o`/`.bin`.
- **Explorator 90 Programe**: tabel filtrabil cu toate cele 90 de programe oficiale (dimensiuni, raport, biți/instr) și deschidere cu un click în tab-ul de codare.

### 8. Rularea Suitei Automate de Teste (`34` teste unitare, de integrare, Web UI, execuție OS și audit AST)
```bash
python3 -m unittest discover -s tests -p "test_*.py" -v
```
Suita verifică automat:
- Parsarea, idempotența și echivalența binară `format_asm` pe **106 / 106** programe (`90` oficiale + `16` sintetice `h01..h16`).
- Echivalența **106 / 106 byte-for-byte** față de GNU `as --32` (inclusiv SIB `(%esp)`/`(%ebp)`/`(,%eax,8)`, deplasamente la frontieră `-129/-128/127/128`, relaxări în cascadă `rel8 -> rel32` la exact `128` octeți în `h09.asm`, salturi indirecte `*table(,%ecx,4)`, FPU x87, SSE/SSE2, UTF-8 și comentarii bloc).
- Link-area și execuția reală pe Linux a obiectelor `.o` generate (`ld -m elf_i386` și `gcc -m32`).
- Decodarea **106 / 106 fără pierderi** a formatului `.x86c v3` (inclusiv re-asamblare independentă cu GNU `as --32`), compatibilitatea inversă cu containere `v1`/`v2`/`v3`, garanția anti-regresie (`len(v3) <= len(v2)` pe toate 106 programe), invarianții `profile_compact_bits`, opțiunea `--preserve-labels` și programe adversariale (`%gs:`, `.set`, `.p2align`, `.short`, `.zero`).
- Serverul Web UI offline + endpoint-urile JSON (inclusiv `bit_breakdown` și protecția la path-traversal) și auditul static AST pe toate cele 12 fișiere din `src/`: **zero biblioteci de Assembly/disassembly** și **zero subprocese** în modulele core.

---

## Rezultate Experimentale & Exemple Reprezentative (`X86C v3`)

Tabelul complet pe toate cele **90 de programe oficiale** se găsește în [out/benchmark_report.md](out/benchmark_report.md). Mai jos sunt exemple reprezentative (alături de progresul `v2 -> v3`):

| Program | Instrucțiuni | Sursă `.asm` | ELF32 `.o` | Std `.text` | Std Payload (`.text+.data+.rodata`) | `v2` (B) | **Compact `.x86c` (`v3`)** | **`Std / .x86c`** | **`ASM / .x86c`** | Biți / Instr | Round-Trip |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| `1.asm` *(minimal syscall)* | 7 | 168 B | 596 B | 26 B | 26 B | 10 B | **9 B** | **2.89x** | **18.67x** | 10.3 | PASS |
| `6.asm` *(acces memorie `.data`)* | 6 | 156 B | 660 B | 28 B | 32 B | 7 B | **7 B** | **4.57x** | **22.29x** | 9.3 | PASS |
| `20.asm` *(vector `.long` + memorie)* | 6 | 212 B | 736 B | 26 B | 50 B | 13 B | **11 B** | **4.55x** | **19.27x** | 14.7 | PASS |
| `8.asm` *(Hello, world! syscall)* | 8 | 249 B | 740 B | 34 B | 49 B | 19 B | **18 B** | **2.72x** | **13.83x** | 18.0 | PASS |
| `10.asm` *(64-bit mul/idiv + printf)* | 26 | 679 B | 1,232 B | 129 B | 206 B | 69 B | **66 B** | **3.12x** | **10.29x** | 20.3 | PASS |
| `69.asm` *(numere mari Bernoulli, 157 instr)* | 157 | 3,422 B | 2,372 B | 510 B | 557 B | 267 B | **257 B** | **2.17x** | **13.32x** | 13.1 | PASS |
| `70.asm` *(serie Taylor `exp(x)` în SSE2)* | 44 | 1,024 B | 1,160 B | 170 B | 187 B | 74 B | **71 B** | **2.63x** | **14.42x** | 12.9 | PASS |
| `86.asm` *(citire + afișare `scanf`/`printf`)* | 16 | 387 B | 940 B | 62 B | 88 B | 25 B | **22 B** | **4.00x** | **17.59x** | 11.0 | PASS |
| `87.asm` *(matrice adiacență grafuri)* | 78 | 1,703 B | 1,684 B | 304 B | 322 B | 98 B | **96 B** | **3.35x** | **17.74x** | 9.8 | PASS |
| `94.asm` *(entropie SSE2 + validare NaN)* | 70 | 1,751 B | 1,296 B | 254 B | 307 B | 157 B | **144 B** | **2.13x** | **12.16x** | 16.5 | PASS |
| `100.asm` *(apeluri CDECL `f`/`g` + validare)* | 39 | 844 B | 1,124 B | 126 B | 175 B | 74 B | **71 B** | **2.46x** | **11.89x** | 14.6 | PASS |
| `105.asm` *(combinări `C(n,k)` DP 2D)* | 62 | 1,346 B | 1,276 B | 185 B | 225 B | 92 B | **90 B** | **2.50x** | **14.96x** | 11.6 | PASS |
| **TOTAL Oficial (`90` programe)** | **2,310** | **54,018 B** | **82,808 B** | **7,270 B** | **9,429 B** | **3,982 B** | **3,814 B** | **2.472x** | **14.163x** | **13.21** | **90/90 PASS** |
| **TOTAL Hidden Sintetic (`16` programe)** | **527** | **13,854 B** | **15,612 B** | **1,907 B** | **2,661 B** | **1,157 B** | **1,074 B** | **2.478x** | **12.899x** | **16.30** | **16/16 PASS** |
