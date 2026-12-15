.globl main
.data
L0:
    .long 15
.text
main:
    movl $0, %eax
    movl %eax, L0
    movl L0, %ebx
    movl $1, %eax
    movl $0, %ebx
    int $128
