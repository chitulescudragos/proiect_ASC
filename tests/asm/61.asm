.data
v:          .long 14, -3, 5, 6, 1
.equ n, (. - v) / 4

.section .rodata
format:     .asciz "Suma = %lld, cât = %d, rest = %d\n"
mesaj:      .asciz "Vectorul gol nu are medie."

.text
.globl main
main:
    pushl %esi
    pushl %edi
    movl $n, %ecx
    testl %ecx, %ecx
    jz gol

    xorl %esi, %esi
    xorl %edi, %edi

aduna:
    decl %ecx
    movl v(,%ecx,4), %eax
    cltd
    addl %eax, %esi
    adcl %edx, %edi
    testl %ecx, %ecx
    jnz aduna

    movl %esi, %eax
    movl %edi, %edx
    movl $n, %ecx
    idivl %ecx

    pushl %edx
    pushl %eax
    pushl %edi
    pushl %esi
    pushl $format
    call printf
    addl $20, %esp
    xorl %eax, %eax
    jmp iesire

gol:
    pushl $mesaj
    call puts
    addl $4, %esp
    movl $1, %eax

iesire:
    popl %edi
    popl %esi
    ret
