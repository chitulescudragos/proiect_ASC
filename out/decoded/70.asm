.section .rodata
citire:
    .asciz "%d"
afisare:
    .asciz "%.7g\n"
unu:
    .double 1.0
.bss
x:
    .space 4
.text
.globl main
main:
    subl $4, %esp
    pushl $x
    pushl $citire
    call scanf
    addl $12, %esp
    cmpl $1, %eax
    jne invalid
    movl x, %eax
    cmpl $-88, %eax
    jl invalid
    cmpl $88, %eax
    jg invalid
    testl %eax, %eax
    jns incepe
    negl %eax
incepe:
    cvtsi2sd %eax, %xmm2
    movsd unu, %xmm0
    movsd unu, %xmm1
    xorl %ecx, %ecx
termen:
    incl %ecx
    cvtsi2sd %ecx, %xmm3
    mulsd %xmm2, %xmm1
    divsd %xmm3, %xmm1
    movsd %xmm0, %xmm4
    addsd %xmm1, %xmm0
    ucomisd %xmm4, %xmm0
    jne termen
    cmpl $0, x
    jge converteste
    movsd unu, %xmm1
    divsd %xmm0, %xmm1
    movsd %xmm1, %xmm0
converteste:
    cvtsd2ss %xmm0, %xmm0
    movd %xmm0, %eax
rezultat:
    cvtss2sd %xmm0, %xmm0
    subl $12, %esp
    movl $afisare, (%esp)
    movsd %xmm0, 4(%esp)
    call printf
    addl $12, %esp
    xorl %eax, %eax
    ret
invalid:
    movl $1, %eax
    ret
