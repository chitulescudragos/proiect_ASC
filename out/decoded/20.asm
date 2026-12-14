.data
n:
    .long 5
v:
    .long 10, 20, 30, 40, 50
.text
.globl main
main:
    leal v, %edi
    movl $0, %ecx
citire:
    movl (%edi, %ecx, 4), %edx
etexit:
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
