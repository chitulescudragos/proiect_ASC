.data
x:
    .long 15
copie:
    .long 0
.text
.globl main
main:
    movl x, %eax
    movl %eax, %ebx
    movl %ebx, copie
    movl $16, %edx
    movl $16, x
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
