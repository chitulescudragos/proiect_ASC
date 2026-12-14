.data
number:
    .float 2.718281828
logResult:
    .space 4
format:
    .asciz "%f\n"
.text
.globl main
main:
    subl $12, %esp
    flds number
    fstps (%esp)
    call logf
    fstps logResult
et_printf:
    cvtss2sd logResult, %xmm0
    movsd %xmm0, 4(%esp)
    movl $format, (%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
