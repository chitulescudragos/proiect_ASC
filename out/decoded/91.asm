.globl main
.data
L0:
    .float 2.7182817459106445
L1:
    .space 4
L2:
    .asciz "%f\n"
.text
main:
    subl $12, %esp
    flds L0
    fstps (%esp)
    call logf
    fstps L1
    cvtss2sd L1, %xmm0
    movsd %xmm0, 4(%esp)
    movl $L2, (%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
