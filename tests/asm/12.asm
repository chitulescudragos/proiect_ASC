.text
.globl main
main:
    movl $-8, %eax
    movl %eax, %ebx
    movl %eax, %ecx
    movl %eax, %edx

    shrl $1, %eax
    sarl $1, %ebx
    shll $1, %ecx
    sall $1, %edx

rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
