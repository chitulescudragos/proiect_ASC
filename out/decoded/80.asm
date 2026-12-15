.globl main
.data
L0:
    .long 2
L1:
    .long 3
L2:
    .space 4
L3:
    .asciz "s = %ld, EAX = %ld, EBX = %ld\n"
.text
L4:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    movl 8(%ebp), %eax
    addl 12(%ebp), %eax
    movl 16(%ebp), %ebx
    movl %eax, (%ebx)
    popl %ebx
    popl %ebp
    ret
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    subl $4, %esp
    movl $5, %eax
    movl $6, %ebx
    pushl %eax
    pushl $L2
    pushl L1
    pushl L0
    call L4
    addl $12, %esp
    popl %eax
    pushl %ebx
    pushl %eax
    pushl L2
    pushl $L3
    call printf
    movl -4(%ebp), %ebx
    xorl %eax, %eax
    leave
    ret
