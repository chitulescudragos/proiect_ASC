.data
x:
    .long 15
.text
.globl main
main:
    movl $0, %eax
    movl %eax, x
    movl x, %ebx
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
