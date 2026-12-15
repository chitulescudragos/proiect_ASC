.globl main
.text
main:
    movl $-8, %eax
    movl %eax, %ebx
    movl %eax, %ecx
    movl %eax, %edx
    shrl $1, %eax
    sarl $1, %ebx
    shll $1, %ecx
    shll $1, %edx
    movl $1, %eax
    movl $0, %ebx
    int $128
