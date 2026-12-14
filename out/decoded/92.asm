.data
v:
    .float 1.0, 2.0, 3.0, 4.0
n:
    .long (. - v) / 4
result:
    .space 4
format:
    .asciz "Media = %g\n"
.text
.globl main
main:
    xorl %ecx, %ecx
    xorps %xmm0, %xmm0
    cmpl $0, n
    je vector_gol
aduna:
    movss v(, %ecx, 4), %xmm1
    addss %xmm1, %xmm0
    incl %ecx
    cmpl n, %ecx
    jb aduna
    cvtsi2ss %ecx, %xmm1
    divss %xmm1, %xmm0
    movss %xmm0, result
et_exit:
    cvtss2sd %xmm0, %xmm0
    subl $12, %esp
    movl $format, (%esp)
    movsd %xmm0, 4(%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
vector_gol:
    movl $1, %eax
    ret
