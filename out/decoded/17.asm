.data
n:
    .long 5
.bss
s:
    .space 4
.text
.globl main
main:
    movl $0, %ecx
    movl $0, s
etloop:
    cmpl n, %ecx
    jge etexit
    addl %ecx, s
    incl %ecx
    jmp etloop
etexit:
rezultat:
    movl $1, %eax
    movl $0, %ebx
    int $128
