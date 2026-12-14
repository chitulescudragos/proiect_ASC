.section .rodata
primul:
    .ascii "Text 1\n"
.equ lungime_1, . - primul
al_doilea:
    .ascii "Text 2\n"
.equ lungime_2, . - al_doilea
.text
.globl main
main:
    jmp scrie_al_doilea
    movl $4, %eax
    movl $1, %ebx
    movl $primul, %ecx
    movl $lungime_1, %edx
    int $128
scrie_al_doilea:
    movl $4, %eax
    movl $1, %ebx
    movl $al_doilea, %ecx
    movl $lungime_2, %edx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
