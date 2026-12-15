.globl main
.section .rodata
L0:
    .asciz "Hello, world!\n"
.text
main:
    movl $4, %eax
    movl $1, %ebx
    movl $L0, %ecx
    movl $14, %edx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
