.globl main
.data
L0:
    .long 10, 20, 30, 40, 50
.text
main:
    leal L0, %ebx
    movl $3, %eax
    movl $5, -8(%ebx, %eax, 4)
    leal L0, %edi
    movl $3, %ecx
    movl $0, (%edi, %ecx, 4)
    movl $1, %eax
    movl $0, %ebx
    int $128
