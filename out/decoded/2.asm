.globl main
.data
L0:
    .long 10, 20, 30, 40, 50, 60
.text
main:
    movl $L0, %eax
    movl (%eax), %ebx
    movl 4(%eax), %ecx
    movl $8, %edx
    movl (%eax, %edx), %esi
    movl 4(%eax, %edx), %edi
    movl $1, %edx
    movl 16(%eax, %edx, 4), %edx
    movl $1, %eax
    movl $0, %ebx
    int $128
