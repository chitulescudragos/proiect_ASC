.data
        .balign 4
buf:    .long 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160

.text
.globl main
main:
    pushl %ebp
    movl  %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    subl  $320, %esp

    # %esp base addressing (SIB 0x24 / disp8 / disp32)
    movl $1, (%esp)
    movl $2, 4(%esp)
    movl $3, 256(%esp)
    movl (%esp), %eax
    addl 4(%esp), %eax
    addl 256(%esp), %eax

    # %ebp base addressing (mod=01 disp8=0 / disp8 boundary / disp32 boundary)
    movl (%ebp), %ebx
    movl -128(%ebp), %ecx
    movl -129(%ebp), %edx

    # %ebp + index*scale
    xorl %ecx, %ecx
    movl (%ebp,%ecx,4), %esi
    movl -16(%ebp,%ecx,4), %edi

    # Index-only SIB (base=None, mod=00, rm=100, base=101, disp32=0)
    movl $1, %eax
    movl $2, %edx
    movl $3, %esi
    movl $4, %edi
    leal (,%eax,1), %ebx
    leal (,%edx,2), %ecx
    leal (,%esi,4), %ebx
    leal (,%edi,8), %ecx
    movl (,%eax,1), %eax
    movl (,%edx,2), %edx
    movl (,%esi,4), %esi
    movl (,%edi,8), %edi

    # Symbol + displacement + base + scaled index
    xorl %ebx, %ebx
    movl $2, %ecx
    movl buf+16(%ebx,%ecx,4), %eax
    leal buf+16(%ebx,%ecx,4), %edx

    addl $320, %esp
    popl %edi
    popl %esi
    popl %ebx
    popl %ebp

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
