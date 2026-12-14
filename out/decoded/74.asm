.data
numar:
    .long 20
primul:
    .long 0
format:
    .asciz "%d %d %d\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    movl $30, %eax
    pushl $10
    pushl numar
    pushl %eax
varf:
    popl primul
    popl %ecx
    popl %edx
    pushl %edx
    pushl %ecx
    pushl primul
    pushl $format
    call printf
    xorl %eax, %eax
    leave
    ret
