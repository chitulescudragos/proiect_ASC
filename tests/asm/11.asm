.text
.globl main
main:
    movl $0b1100, %eax
    movl $0b1010, %ebx

    movl %eax, %ecx
    notl %ecx

    movl %eax, %edx
    orl %ebx, %edx

    movl %eax, %esi
    xorl %ebx, %esi

    testl %ebx, %eax
dupa_test:
    andl %ebx, %eax

rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $0x80
