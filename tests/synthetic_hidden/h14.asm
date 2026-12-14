.data
        .balign 16
v_flt:  .float 1.5, 4.0, 9.0, 16.0
lim_lo: .float 0.5
lim_hi: .float 10.0
int_x:  .long 25

.bss
res_f:  .space 4
res_d:  .space 8
res_i:  .space 4

.text
.globl main
main:
    xorps    %xmm0, %xmm0
    cvtsi2ss int_x, %xmm1
    sqrtss   %xmm1, %xmm1
    addss    v_flt, %xmm0
    mulss    v_flt+4, %xmm0
    subss    lim_lo, %xmm0
    divss    %xmm1, %xmm0
    maxss    lim_lo, %xmm0
    minss    lim_hi, %xmm0

    ucomiss  lim_lo, %xmm0
    jb       sub_limita

    movss    %xmm0, res_f
    cvttss2si %xmm0, %eax
    movl     %eax, res_i
    movd     %xmm0, %edx
    movd     %edx, %xmm2
    cvtss2sd %xmm2, %xmm3
    movsd    %xmm3, res_d

sub_limita:
    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
