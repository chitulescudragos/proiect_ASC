.data
        .balign 16
vec_ps: .float 1.0, 4.0, 9.0, 16.0
        .balign 16
vec_pd: .double 2.0, 8.0
s_flt:  .float 3.5
        .balign 8
s_dbl:  .double 6.25
i_src:  .long 42

.bss
        .balign 16
out_ps: .space 16
        .balign 16
out_pd: .space 16
out_i:  .space 4

.text
.globl main
main:
    # Packed aligned & unaligned moves
    movaps vec_ps, %xmm0
    movups %xmm0, out_ps
    movapd vec_pd, %xmm1
    movupd %xmm1, out_pd

    # Scalar single-precision SSE
    xorps  %xmm2, %xmm2
    movss  s_flt, %xmm3
    addss  %xmm3, %xmm2
    subss  vec_ps, %xmm2
    mulss  vec_ps+4, %xmm2
    divss  %xmm3, %xmm2
    sqrtss vec_ps+8, %xmm4
    minss  %xmm4, %xmm2
    maxss  %xmm3, %xmm2
    ucomiss %xmm3, %xmm2
    movss  %xmm2, out_ps

    # Scalar double-precision SSE2
    xorpd  %xmm5, %xmm5
    movsd  s_dbl, %xmm6
    addsd  %xmm6, %xmm5
    subsd  vec_pd, %xmm5
    mulsd  vec_pd+8, %xmm5
    divsd  %xmm6, %xmm5
    sqrtsd vec_pd+8, %xmm7
    ucomisd %xmm7, %xmm5
    movsd  %xmm5, out_pd

    # Conversions and movd
    cvtss2sd %xmm2, %xmm0
    cvtsd2ss %xmm5, %xmm1
    cvtsi2ss i_src, %xmm3
    cvtsi2sd i_src, %xmm4
    cvttss2si %xmm3, %eax
    movd     %eax, %xmm6
    movd     %xmm6, %edx
    movl     %edx, out_i

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
