.globl main
.data
L0:
    .long 99
L1:
    .long 7
L2:
    .long 16
L3:
    .ascii "PASS\n"
L4:
    .ascii "FAIL\n"
.text
main:
    movl L0, %eax
    xorl %edx, %edx
    divl L2
    movl %eax, %esi
    movl L1, %eax
    mull L2
    addl %eax, %esi
    movl L0, %ecx
    movl L1, %edx
    shrl $4, %ecx
    shll $4, %edx
    addl %edx, %ecx
    cmpl %ecx, %esi
    jne L5
    movl $L3, %ecx
    jmp L6
L5:
    movl $L4, %ecx
L6:
    movl $4, %eax
    movl $1, %ebx
    movl $5, %edx
    int $128
    movl $1, %eax
    xorl %ebx, %ebx
    int $128
