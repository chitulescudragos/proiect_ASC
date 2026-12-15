.globl main
.data
L0:
    .long 2
L1:
    .long 1
L2:
    .long 3
L3:
    .space 4
L4:
    .asciz "e = %u\n"
.text
main:
    pushl %ebp
    movl %esp, %ebp
    movl L1, %eax
    addl L2, %eax
    pushl %eax
    movl L0, %eax
    addl L2, %eax
    pushl %eax
    movl L0, %eax
    subl L1, %eax
    pushl %eax
    movl L0, %eax
    addl L1, %eax
    pushl %eax
    popl %eax
    popl %ecx
    mull %ecx
    pushl %eax
    popl %eax
    popl %ecx
    mull %ecx
    popl %ecx
    divl %ecx
    movl %eax, L3
    pushl L3
    pushl $L4
    call printf
    xorl %eax, %eax
    leave
    ret
