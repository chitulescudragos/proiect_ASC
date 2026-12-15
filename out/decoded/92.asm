.globl main
.data
L0:
    .float 1.0, 2.0, 3.0, 4.0
L1:
    .long (. - L0) / 4
L2:
    .space 4
L3:
    .asciz "Media = %g\n"
.text
main:
    xorl %ecx, %ecx
    xorps %xmm0, %xmm0
    cmpl $0, L1
    je L5
L4:
    movss L0(, %ecx, 4), %xmm1
    addss %xmm1, %xmm0
    incl %ecx
    cmpl L1, %ecx
    jb L4
    cvtsi2ss %ecx, %xmm1
    divss %xmm1, %xmm0
    movss %xmm0, L2
    cvtss2sd %xmm0, %xmm0
    subl $12, %esp
    movl $L3, (%esp)
    movsd %xmm0, 4(%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L5:
    movl $1, %eax
    ret
