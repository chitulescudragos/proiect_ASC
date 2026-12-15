.globl main
.data
L0:
    .float 1.0
L1:
    .float 2.0
L2:
    .float 4.0
L3:
    .float 6.0
L4:
    .float 0.0
L5:
    .float 4.0
L6:
    .asciz "Distanta = %g, dupa limitare = %g\n"
.text
L7:
    movss 12(%esp), %xmm0
    subss 4(%esp), %xmm0
    mulss %xmm0, %xmm0
    movss 16(%esp), %xmm1
    subss 8(%esp), %xmm1
    mulss %xmm1, %xmm1
    addss %xmm1, %xmm0
    sqrtss %xmm0, %xmm0
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    pushl L3
    pushl L2
    pushl L1
    pushl L0
    call L7
    addl $16, %esp
    cvtss2sd %xmm0, %xmm1
    maxss L4, %xmm0
    minss L5, %xmm0
    cvtss2sd %xmm0, %xmm0
    subl $32, %esp
    movl $L6, (%esp)
    movsd %xmm1, 4(%esp)
    movsd %xmm0, 12(%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
