.globl main
.globl entropy
.data
L0:
    .float 0.5, 0.25, 0.25, 0.0
L1:
    .float 1.0
L2:
    .double 0.999999
L3:
    .double 1.000001
L4:
    .long 2143289344
L5:
    .asciz "H = %g biti\n"
.text
entropy:
    pushl %ebp
    movl %esp, %ebp
    pushl %esi
    pushl %edi
    subl $32, %esp
    movl 8(%ebp), %edi
    testl %edi, %edi
    je L8
    cvttss2si 12(%ebp), %esi
    testl %esi, %esi
    jle L8
    cvtsi2ss %esi, %xmm0
    ucomiss 12(%ebp), %xmm0
    jne L8
    xorpd %xmm0, %xmm0
    movsd %xmm0, -16(%ebp)
    movsd %xmm0, -24(%ebp)
L6:
    movss (%edi), %xmm0
    xorps %xmm1, %xmm1
    ucomiss %xmm1, %xmm0
    jb L8
    je L7
    ucomiss L1, %xmm0
    ja L8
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
L7:
    addl $4, %edi
    decl %esi
    jne L6
    movsd -24(%ebp), %xmm0
    ucomisd L2, %xmm0
    jb L8
    ucomisd L3, %xmm0
    ja L8
    cvtsd2ss -16(%ebp), %xmm0
    jmp L9
L8:
    movss L4, %xmm0
L9:
    movss %xmm0, (%esp)
    flds (%esp)
    addl $32, %esp
    popl %edi
    popl %esi
    popl %ebp
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    movl $4, %eax
    cvtsi2ss %eax, %xmm0
    subl $4, %esp
    movss %xmm0, (%esp)
    pushl $L0
    call entropy
    addl $8, %esp
    subl $24, %esp
    fstpl 4(%esp)
    movl $L5, (%esp)
    call printf
    xorl %eax, %eax
    leave
    ret
