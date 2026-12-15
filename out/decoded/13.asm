.globl main
.section .rodata
L0:
    .ascii "Text 1\n"
L1:
    .ascii "Text 2\n"
.text
main:
    jmp L2
    movl $4, %eax
    movl $1, %ebx
    movl $L0, %ecx
    movl $7, %edx
    int $128
L2:
    movl $4, %eax
    movl $1, %ebx
    movl $L1, %ecx
    movl $7, %edx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
