.data
x:
    .long 1
format:
    .asciz "%d\n"
.text
.globl main
main:
    pushal
    movl x, %eax
    addl $1, %eax
    movl %eax, x
    popal
rezultat:
    subl $4, %esp
    pushl x
    pushl $format
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
