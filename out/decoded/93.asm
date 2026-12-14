.data
x1:
    .float 1.0
y1:
    .float 2.0
x2:
    .float 4.0
y2:
    .float 6.0
limita_jos:
    .float 0.0
limita_sus:
    .float 4.0
format:
    .asciz "Distanta = %g, dupa limitare = %g\n"
.text
distanta:
    movss 12(%esp), %xmm0
    subss 4(%esp), %xmm0
    mulss %xmm0, %xmm0
    movss 16(%esp), %xmm1
    subss 8(%esp), %xmm1
    mulss %xmm1, %xmm1
    addss %xmm1, %xmm0
    sqrtss %xmm0, %xmm0
    ret
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    pushl y2
    pushl x2
    pushl y1
    pushl x1
    call distanta
    addl $16, %esp
    cvtss2sd %xmm0, %xmm1
    maxss limita_jos, %xmm0
    minss limita_sus, %xmm0
    cvtss2sd %xmm0, %xmm0
    subl $32, %esp
    movl $format, (%esp)
    movsd %xmm1, 4(%esp)
    movsd %xmm0, 12(%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
