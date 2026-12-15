.globl main
.data
L0:
    .float 2.7182817459106445
L1:
    .space 4
L2:
    .asciz "%.8f\n"
.text
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    flds L0
    fstps (%esp)
    call logf
    fstps L1
    flds L1
    subl $16, %esp
    fstpl 4(%esp)
    movl $L2, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
