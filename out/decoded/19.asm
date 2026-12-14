.data
v:
    .long 10, 20, 30, 40, 50
.text
.globl main
main:
    leal v, %ebx
    movl $3, %eax
    movl $5, -8(%ebx, %eax, 4)
    leal v, %edi
    movl $3, %ecx
    movl $0, (%edi, %ecx, 4)
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
