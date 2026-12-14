.data
probabilitati:
    .float 0.5, 0.25, 0.25, 0.0
.equ N, (. - probabilitati) / 4
unu:
    .float 1.0
suma_minima:
    .double 0.999999
suma_maxima:
    .double 1.000001
nan_float:
    .long 2143289344
format:
    .asciz "H = %g biti\n"
.text
.globl entropy
entropy:
    pushl %ebp
    movl %esp, %ebp
    pushl %esi
    pushl %edi
    subl $32, %esp
    movl 8(%ebp), %edi
    testl %edi, %edi
    jz invalid
    cvttss2si 12(%ebp), %esi
    testl %esi, %esi
    jle invalid
    cvtsi2ss %esi, %xmm0
    ucomiss 12(%ebp), %xmm0
    jne invalid
    xorpd %xmm0, %xmm0
    movsd %xmm0, -16(%ebp)
    movsd %xmm0, -24(%ebp)
eveniment:
    movss (%edi), %xmm0
    xorps %xmm1, %xmm1
    ucomiss %xmm1, %xmm0
    jb invalid
    je urmatorul
    ucomiss unu, %xmm0
    ja invalid
    cvtss2sd %xmm0, %xmm1
    addsd -24(%ebp), %xmm1
    movsd %xmm1, -24(%ebp)
    movss %xmm0, (%esp)
    call log2f
    fstps (%esp)
    cvtss2sd (%esp), %xmm0
    cvtss2sd (%edi), %xmm1
    mulsd %xmm1, %xmm0
    movsd -16(%ebp), %xmm1
    subsd %xmm0, %xmm1
    movsd %xmm1, -16(%ebp)
urmatorul:
    addl $4, %edi
    decl %esi
    jnz eveniment
    movsd -24(%ebp), %xmm0
    ucomisd suma_minima, %xmm0
    jb invalid
    ucomisd suma_maxima, %xmm0
    ja invalid
    cvtsd2ss -16(%ebp), %xmm0
    jmp rezultat
invalid:
    movss nan_float, %xmm0
rezultat:
    movss %xmm0, (%esp)
    flds (%esp)
    addl $32, %esp
    popl %edi
    popl %esi
    popl %ebp
    ret
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    movl $N, %eax
    cvtsi2ss %eax, %xmm0
    subl $4, %esp
    movss %xmm0, (%esp)
    pushl $probabilitati
    call entropy
    addl $8, %esp
    subl $24, %esp
    fstpl 4(%esp)
    movl $format, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
