.globl main
.data
    .long 5
L0:
    .long 10, 20, 30, 40, 50
.text
main:
    leal L0, %edi
    movl $0, %ecx
    movl (%edi, %ecx, 4), %edx
    movl $1, %eax
    movl $0, %ebx
    int $128
