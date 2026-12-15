.globl main
.data
L0:
    .float 9.0
L1:
    .float 1.0
L2:
    .space 8
L3:
    .asciz "sqrtf(9) = %.6f, expf(1) = %.6f\n"
.text
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    flds L0
    fstps (%esp)
    call sqrtf
    fstpl L2
    flds L1
    fstps (%esp)
    call expf
    subl $32, %esp
    fstpl 12(%esp)
    fldl L2
    fstpl 4(%esp)
    movl $L3, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
