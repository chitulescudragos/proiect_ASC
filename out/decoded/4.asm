.globl main
.data
L0:
    .long 15
L1:
    .long 0
.text
main:
    movl L0, %eax
    movl %eax, %ebx
    movl %ebx, L1
    movl $16, %edx
    movl $16, L0
    movl $1, %eax
    movl $0, %ebx
    int $128
