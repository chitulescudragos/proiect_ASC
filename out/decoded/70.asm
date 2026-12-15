.globl main
.section .rodata
L0:
    .asciz "%d"
L1:
    .asciz "%.7g\n"
L2:
    .double 1.0
.bss
L3:
    .space 4
.text
main:
    subl $4, %esp
    pushl $L3
    pushl $L0
    call scanf
    addl $12, %esp
    cmpl $1, %eax
    jne L7
    movl L3, %eax
    cmpl $-88, %eax
    jl L7
    cmpl $88, %eax
    jg L7
    testl %eax, %eax
    jns L4
    negl %eax
L4:
    cvtsi2sd %eax, %xmm2
    movsd L2, %xmm0
    movsd L2, %xmm1
    xorl %ecx, %ecx
L5:
    incl %ecx
    cvtsi2sd %ecx, %xmm3
    mulsd %xmm2, %xmm1
    divsd %xmm3, %xmm1
    movsd %xmm0, %xmm4
    addsd %xmm1, %xmm0
    ucomisd %xmm4, %xmm0
    jne L5
    cmpl $0, L3
    jge L6
    movsd L2, %xmm1
    divsd %xmm0, %xmm1
    movsd %xmm1, %xmm0
L6:
    cvtsd2ss %xmm0, %xmm0
    movd %xmm0, %eax
    cvtss2sd %xmm0, %xmm0
    subl $12, %esp
    movl $L1, (%esp)
    movsd %xmm0, 4(%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
L7:
    movl $1, %eax
    ret
