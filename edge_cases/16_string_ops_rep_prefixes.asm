.section .rodata
src_str:    .asciz "StringOps_x86_32_REP_Prefixes!"
src_len = . - src_str
cmp_str:    .asciz "StringOps_x86_32_REP_Prefixes?"

.data
src_words:  .long 11, 22, 33, 44, 55, 66, 77, 88

.bss
dst_bytes:  .space 64
dst_words:  .space 32

.text
.globl main
main:
    cld

    # rep stosb: fill dst_bytes with 0x20 (' ')
    movl $dst_bytes, %edi
    movb $' ', %al
    movl $64, %ecx
    rep stosb

    # rep stosl: zero dst_words
    movl $dst_words, %edi
    xorl %eax, %eax
    movl $8, %ecx
    rep stosl

    # rep movsb: copy src_str -> dst_bytes
    movl $src_str, %esi
    movl $dst_bytes, %edi
    movl $src_len, %ecx
    rep movsb

    # rep movsl: copy src_words -> dst_words
    movl $src_words, %esi
    movl $dst_words, %edi
    movl $8, %ecx
    rep movsl

    # repe cmpsb: compare src_str and cmp_str
    movl $src_str, %esi
    movl $cmp_str, %edi
    movl $src_len, %ecx
    repe cmpsb

    # repne scasb: find NUL byte in dst_bytes
    movl $dst_bytes, %edi
    xorl %eax, %eax
    movl $64, %ecx
    repne scasb

    # lodsl: load first dword from dst_words into %eax
    movl $dst_words, %esi
    lodsl

    movl $1, %eax
    xorl %ebx, %ebx
    int  $0x80
