.data
arr:    .long 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12
mat:    .space 256

.text
.globl main
main:
    pushl %ebp
    movl %esp, %ebp
    pushl %ebx
    pushl %esi
    pushl %edi
    subl $256, %esp

    movl $11, (%esp)
    movl $22, 4(%esp)
    movl $33, 127(%esp)
    movl $44, 128(%esp)

    movl (%ebp), %eax
    movl -4(%ebp), %ebx
    movl -128(%ebp), %ecx
    movl -129(%ebp), %edx
    movl 4(%ebp), %esi

    xorl %ecx, %ecx
    movl (%ebp,%ecx,4), %eax
    movl 8(%ebp,%ecx,4), %edx

    movl $1, %eax
    movl arr(,%eax,8), %edx
    movl (,%eax,4), %ecx
L_skip_abs:

    leal mat+128, %ebx
    movl $2, %esi
    movl $99, -128(%ebx,%esi,2)
    movl $101, 128(%ebx,%esi,2)

    xorl %edi, %edi
    movl $1, %edx
    movl arr+12(%edi,%edx,4), %eax
    leal (%eax,%edx), %ecx
    leal 16(%ecx,%ebx,1), %esi

    addl $256, %esp
    popl %edi
    popl %esi
    popl %ebx
    popl %ebp

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
