.data
coef:   .double 1.0, -2.5, 3.25, 0.5
n_coef = (. - coef) / 8
x_arg:  .double 2.0
f_tmp:  .float 0.25

.bss
y_out:  .space 8
f_out:  .space 4
k_out:  .space 4

.text
.globl main
main:
    xorpd    %xmm0, %xmm0
    movsd    x_arg, %xmm1
    xorl     %ecx, %ecx

horner:
    cmpl     $n_coef, %ecx
    jae      dupa_horner
    mulsd    %xmm1, %xmm0
    addsd    coef(,%ecx,8), %xmm0
    incl     %ecx
    jmp      horner

dupa_horner:
    cvtsi2sd %ecx, %xmm2
    divsd    %xmm2, %xmm0
    cvtss2sd f_tmp, %xmm3
    subsd    %xmm3, %xmm0

    ucomisd  %xmm3, %xmm0
    ja       pozitiv
    movsd    %xmm3, %xmm0
pozitiv:
    movsd    %xmm0, y_out
    cvtsd2ss %xmm0, %xmm4
    movss    %xmm4, f_out
    cvttsd2si %xmm0, %eax
    movl     %eax, k_out

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
