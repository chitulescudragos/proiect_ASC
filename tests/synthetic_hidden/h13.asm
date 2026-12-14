.data
f_a:    .float 3.5
f_b:    .float 2.0
d_c:    .double 9.0
i_n:    .long 4

.bss
out_f:  .space 4
out_d:  .space 8
out_i:  .space 4

.text
.globl main
main:
    fldz
    fstps out_f
    fld1
    fstpl out_d

    flds  f_a
    fadds f_b
    fmull d_c
    fildl i_n
    fxch  %st(1)
    fsubp %st, %st(1)

    fldl  d_c
    fsqrt
    fdivp %st, %st(1)

    fabs
    fchs
    fchs

    fsts  out_f
    fistpl out_i

    fldpi
    fld1
    fxch
    faddp %st, %st(1)
    fstpl out_d

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
