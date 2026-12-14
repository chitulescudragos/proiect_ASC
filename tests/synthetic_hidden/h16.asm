/* Synthetic hidden test 16:
   Block comments, multi-statement lines with ';', UTF-8 rodata,
   3-op imull, complex .equ/.space arithmetic, and libc call. */
.equ MAX_R, 12
.equ MAX_C, 16
.equ CELL_BYTES, 4

.section .rodata
titlu:  .asciz "Matrice DP (încărcare #100%):\n"
fmt_ok: .asciz "DP[%d][%d] = %d\n"

.bss
dp:     .space (MAX_R + 1) * (MAX_C + 1) * CELL_BYTES

.text
.globl dp_calc, main
.hidden dp_calc

dp_calc:
    pushl %ebp; movl %esp, %ebp
    pushl %ebx; pushl %esi; pushl %edi

    movl  8(%ebp), %ebx
    movl  12(%ebp), %esi
    testl %ebx, %ebx
    jz    caz_baza
    testl %esi, %esi
    jz    caz_baza

    imull $(MAX_C + 1), %ebx, %edi
    addl  %esi, %edi
    movl  dp(,%edi,4), %eax
    testl %eax, %eax
    jnz   iesire_dp

    leal  -1(%esi), %eax
    pushl %eax
    pushl %ebx
    call  dp_calc
    addl  $8, %esp
    movl  %eax, %ecx

    pushl %ecx
    pushl %esi
    leal  -1(%ebx), %eax
    pushl %eax
    call  dp_calc
    addl  $8, %esp
    popl  %ecx
    addl  %ecx, %eax

    imull $(MAX_C + 1), %ebx, %edi
    addl  %esi, %edi
    movl  %eax, dp(,%edi,4)
    jmp   iesire_dp

caz_baza:
    movl  $1, %eax

iesire_dp:
    popl  %edi; popl %esi; popl %ebx
    leave; ret

main:
    pushl %ebp
    movl  %esp, %ebp
    subl  $8, %esp

    pushl $titlu
    call  puts
    addl  $4, %esp

    pushl $4
    pushl $3
    call  dp_calc
    addl  $8, %esp

    pushl %eax
    pushl $4
    pushl $3
    pushl $fmt_ok
    call  printf
    addl  $16, %esp

    xorl  %eax, %eax
    leave
    ret
