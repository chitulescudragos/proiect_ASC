.data
mem_l:  .long 0x10203040
mem_b:  .byte 0x55

.text
.globl main
main:
    movl $100, %eax
    addl $1, %eax
    addl $-128, %eax
    addl $127, %eax
    addl $128, %eax
    addl $-129, %eax

    orl  $0x0f000f00, %eax
    orl  $7, %ebx
    adcl $1, %eax
    adcl $256, %eax
    sbbl $1, %ebx
    sbbl $512, %ebx
    andl $0x7f, %eax
    andl $0x00ff00ff, %eax
    subl $16, %eax
    subl $4096, %eax
    xorl $-1, %ebx
    xorl $0x123456, %eax
    cmpl $0, %eax
    cmpl $1000, %eax
    cmpl $-128, mem_l
    cmpl $1000, mem_l

    testb $0x0f, %al
    testb $0x0f, %bl
    testb $0x80, mem_b
    testl $0xff00, %eax
    testl $0xff00, %ebx
    testl $1, mem_l

    incl %eax
    decl %ebx
    incl mem_l
    decl mem_l
    negl %ebx
    notl %ebx
    clc
    stc
    cld
    nop

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
