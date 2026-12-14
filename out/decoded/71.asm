.section .rodata
a:
    .long 17
b:
    .long 42
format:
    .asciz "XCHG = %d %d\nFXCH = %g %g\n"
.text
.globl main
main:
    movl a, %eax
    movl b, %edx
    xchgl %eax, %edx
    fildl b
    fildl a
    fxch %st(1)
rezultat:
    subl $28, %esp
    movl $format, (%esp)
    movl %eax, 4(%esp)
    movl %edx, 8(%esp)
    fstpl 12(%esp)
    fstpl 20(%esp)
    call printf
    addl $28, %esp
    xorl %eax, %eax
    ret
