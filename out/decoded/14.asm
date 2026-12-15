.globl main
.section .rodata
L0:
    .ascii "a < b\n"
L1:
    .ascii "a >= b\n"
.data
L2:
    .long 5
L3:
    .long -3
.text
main:
    movl L2, %eax
    movl L3, %ebx
    cmpl %ebx, %eax
    jge L4
    movl $L0, %ecx
    movl $6, %edx
    jmp L5
L4:
    movl $L1, %ecx
    movl $7, %edx
L5:
    movl $4, %eax
    movl $1, %ebx
    int $128
    movl $1, %eax
    movl $0, %ebx
    int $128
