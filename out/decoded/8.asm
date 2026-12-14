.section .rodata
salut:
    .asciz "Hello, world!\n"
.equ lungime, . - salut - 1
.text
.globl main
main:
    movl $4, %eax
    movl $1, %ebx
    movl $salut, %ecx
    movl $lungime, %edx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
