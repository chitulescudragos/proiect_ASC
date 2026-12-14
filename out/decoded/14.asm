.data
a:
    .long 5
b:
    .long -3
.section .rodata
mai_mic:
    .ascii "a < b\n"
.equ lungime_mic, . - mai_mic
cel_putin_egal:
    .ascii "a >= b\n"
.equ lungime_mare, . - cel_putin_egal
.text
.globl main
main:
    movl a, %eax
    movl b, %ebx
    cmpl %ebx, %eax
decizie:
    jge a_mare
    movl $mai_mic, %ecx
    movl $lungime_mic, %edx
    jmp scrie
a_mare:
    movl $cel_putin_egal, %ecx
    movl $lungime_mare, %edx
scrie:
    movl $4, %eax
    movl $1, %ebx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
