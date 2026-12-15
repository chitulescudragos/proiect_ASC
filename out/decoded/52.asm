.globl main
.section .rodata
L0:
    .asciz "%d %d\n"
.text
main:
    pushl %ebx
    movl $17, %eax
    movl $42, %ebx
    xorl %ebx, %eax
    xorl %eax, %ebx
    xorl %ebx, %eax
    subl $12, %esp
    pushl %ebx
    pushl %eax
    pushl $L0
    call printf
    addl $24, %esp
    popl %ebx
    xorl %eax, %eax
    ret
