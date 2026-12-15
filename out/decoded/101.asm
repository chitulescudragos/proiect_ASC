.globl proc
.globl main
.section .rodata
L0:
    .asciz "%ld "
.text
proc:
    pushl %ebp
    movl %esp, %ebp
    pushl 8(%ebp)
    pushl $L0
    call printf
    movl 8(%ebp), %eax
    testl %eax, %eax
    je L1
    decl %eax
    movl %eax, (%esp)
    call proc
L1:
    leave
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $4, %esp
    pushl $5
    call proc
    movl $10, (%esp)
    call putchar
    xorl %eax, %eax
    leave
    ret
