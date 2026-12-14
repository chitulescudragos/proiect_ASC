.data
b_val:      .byte 0x7f, -128, 255
            .balign 2
w_val:      .word 0x1234, -32768
            .balign 4
l_val:      .long 0, -1, 127, 128, -128, -129, 0x7fffffff, 0x80000000, -2147483648
q_val:      .quad 0x1122334455667788

.bss
acc_b:      .space 1
            .balign 2
acc_w:      .space 2
            .balign 4
acc_l:      .space 4

.text
.globl main
main:
    movb b_val, %al
    addb $'A', %al
    subb $'\n', %al
    movb %al, acc_b

    movw w_val, %ax
    movw %ax, acc_w

    movl l_val, %eax
    movl %eax, acc_l

    movl $-129, %ebx
    movl $-128, %ecx
    movl $-1, %edx
    movl $0, %esi
    movl $127, %edi
    addl $128, %ebx
    addl $0x7fffffff, %ecx
    subl $0x80000000, %edx
    addl $-2147483648, %esi
    cmpl $'+', %edi

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
