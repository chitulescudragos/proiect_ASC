.globl main
.text
main:
    movl $12, %eax
    movl $10, %ebx
    movl %eax, %ecx
    notl %ecx
    movl %eax, %edx
    orl %ebx, %edx
    movl %eax, %esi
    xorl %ebx, %esi
    testl %ebx, %eax
    andl %ebx, %eax
    movl $1, %eax
    movl $0, %ebx
    int $128
