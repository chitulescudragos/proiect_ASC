.globl main
.section .rodata
L0:
    .long 17
L1:
    .long 42
L2:
    .asciz "XCHG = %d %d\nFXCH = %g %g\n"
.text
main:
    movl L0, %eax
    movl L1, %edx
    xchgl %eax, %edx
    fildl L1
    fildl L0
    fxch %st(1)
    subl $28, %esp
    movl $L2, (%esp)
    movl %eax, 4(%esp)
    movl %edx, 8(%esp)
    fstpl 12(%esp)
    fstpl 20(%esp)
    call printf
    addl $28, %esp
    xorl %eax, %eax
    ret
