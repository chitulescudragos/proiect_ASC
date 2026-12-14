.data
sb_val: .byte -17, 42
        .balign 2
sw_val: .word -300, 500
        .balign 4
sl_val: .long 0x12345678

.text
.globl main
main:
    pushal
    movsbl sb_val, %eax
    movzbl sb_val+1, %ebx
    movswl sw_val, %ecx
    movzwl sw_val+2, %edx

    movw $0x1234, %ax
    addw $15, %ax
    addw $1024, %ax
    subw sw_val, %ax
    cmpw $500, %ax
    cmpb $-17, sb_val

    xchgl %eax, %ecx
    xchgl %edx, %eax
    xchgl %ebx, %edx
    xchgw %bx, %cx
    xchgb %bl, %bh

    pushw $12
    popw %ax
    pushl $15
    pushl $1024
    popl %edx
    popl %ecx
    popal

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
