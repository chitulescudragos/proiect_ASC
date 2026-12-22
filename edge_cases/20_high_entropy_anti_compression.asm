.data
p_seed: .long 0x9e3779b1
p_div:  .long 997

.text
.globl main
main:
    pushal
    movl p_seed, %eax
    movl $104729, %ebx
    movl $1299709, %ecx
    movl $15485863, %edx
    movl $32452843, %esi
    movl $49979687, %edi

    bsfl %ebx, %edx
    bsrl %ecx, %esi
    popcntl %edi, %eax

    btl  $3, %ebx
    btsl $11, %ecx
    btrl $19, %edx
    btcl $29, %esi
    btl  %eax, %edi

    clc
    rcll $1, %eax
    rorl $7, %ebx
    sarl $5, %ecx
    movb $3, %cl
    shll %cl, %edx
    rorl %cl, %esi
    sarl %cl, %edi

    imull %ebx
    imull %esi, %ecx
    imull $131, %edx, %edi
    imull $65537, %ecx, %ebx

    movl $1000003, %eax
    cltd
    idivl p_div

    xchgl %eax, %esi
    xchgl %ebx, %edi
    xchgl %ecx, %edx
    xchgl %edx, %eax

    notl %ebx
    negl %ecx
    adcl $7919, %edx
    sbbl $17389, %esi

    movl $5, %ecx
    jecxz skip_ent_loop
ent_loop:
    xorl $28657, %eax
    rorl $3, %eax
    addl $514229, %edi
    loop ent_loop

skip_ent_loop:
    movl $0, %eax
    cpuid
    popal

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
