.data
x:
    .long 2
y:
    .long 3
s:
    .space 4
format:
    .asciz "s = %ld, EAX = %ld, EBX = %ld\n"
.text
add:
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
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    subl $4, %esp
    movl $5, %eax
    movl $6, %ebx
    pushl %eax
    pushl $s
    pushl y
    pushl x
    call add
    addl $12, %esp
    popl %eax
dupa_apel:
    pushl %ebx
    pushl %eax
    pushl s
    pushl $format
    call printf
    movl -4(%ebp), %ebx
    xorl %eax, %eax
    leave
    ret
