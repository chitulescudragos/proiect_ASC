.data
mask:   .long 0x80010010

.text
.globl main
main:
    pushl %ebx
    movl mask, %eax
    movl $5, %ecx

    shll $1, %eax
    shll $5, %eax
    shll %cl, %eax
    shrl $1, %eax
    shrl $3, %eax
    shrl %cl, %eax
    sarl $1, %eax
    sarl $4, %eax
    sarl %cl, %eax
    sall $2, %eax

    roll $1, %eax
    roll $7, %eax
    roll %cl, %eax
    rorl $1, %eax
    rorl $3, %eax
    rorl %cl, %eax
    rcll $1, %eax
    rcrl $1, %eax

    movl mask, %ebx
    bsfl %ebx, %edx
    bsrl %ebx, %esi
    popcntl %ebx, %edi

    btl  $4, %ebx
    btsl $5, %ebx
    btrl $4, %ebx
    btcl $31, %ebx
    btl  %edx, %ebx

    movl $0, %eax
    cpuid
    popl %ebx

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
