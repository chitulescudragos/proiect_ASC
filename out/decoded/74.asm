.globl main
.data
L0:
    .long 20
L1:
    .long 0
L2:
    .asciz "%d %d %d\n"
.text
main:
    pushl %ebp
    movl %esp, %ebp
    subl $8, %esp
    movl $30, %eax
    pushl $10
    pushl L0
    pushl %eax
    popl L1
    popl %ecx
    popl %edx
    pushl %edx
    pushl %ecx
    pushl L1
    pushl $L2
    call printf
    xorl %eax, %eax
    leave
    ret
