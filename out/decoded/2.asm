.data
v:
    .long 10, 20, 30, 40, 50, 60
.text
.globl main
main:
    movl $v, %eax
    movl (%eax), %ebx
    movl 4(%eax), %ecx
    movl $8, %edx
    movl (%eax, %edx), %esi
    movl 4(%eax, %edx), %edi
    movl $1, %edx
    movl 16(%eax, %edx, 4), %edx
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
