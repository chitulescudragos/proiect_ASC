.data
b_bounds:   .byte 0, -1, 127, -128, 0b10101010
            .balign 2
w_bounds:   .word 0, -1, 32767, -32768, 0755
            .balign 4
l_bounds:   .long 0, -1, 127, 128, -128, -129, 32767, -32768
            .long 0x7fffffff, -2147483648, 0xffffffff, 0b10101010, 0755

.text
.globl main
main:
    movl $0, %eax
    movl $-1, %ebx
    movl $127, %ecx
    movl $128, %edx
    movl $-128, %esi
    movl $-129, %edi

    addl $0, %eax
    addl $-1, %ebx
    addl $127, %ecx
    addl $128, %edx
    addl $-128, %esi
    addl $-129, %edi

    cmpl $32767, %eax
    cmpl $-32768, %ebx
    cmpl $0x7fffffff, %ecx
    cmpl $-2147483648, %edx
    cmpl $0xffffffff, %esi

    orl  $0b10101010, %eax
    andl $0755, %ebx
    xorl $0x7fffffff, %ecx
    subl $-2147483648, %edx

    movb $'A', %al
    addb $'+', %al
    cmpb $'\n', %al
    cmpb $'\0', %al
    movb $'\\', %bl

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
