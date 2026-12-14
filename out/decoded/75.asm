.data
x:
    .long 2
y:
    .long 1
z:
    .long 3
e:
    .space 4
format:
    .asciz "e = %u\n"
.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    movl y, %eax
    addl z, %eax
    pushl %eax
    movl x, %eax
    addl z, %eax
    pushl %eax
    movl x, %eax
    subl y, %eax
    pushl %eax
    movl x, %eax
    addl y, %eax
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
    movl %eax, e
    pushl e
    pushl $format
    call printf
    xorl %eax, %eax
    leave
    ret
